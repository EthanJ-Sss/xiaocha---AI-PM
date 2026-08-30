#!/usr/bin/env python3
"""
Fitness Tool Module - Persistent Health & Fitness Tracking

File-backed fitness data management: user profile, meal logging, workout tracking,
weight history, water intake, training plans, and gamification progress.

Storage: ~/.hermes/fitness/ with JSONL for append-heavy data (meals, weights)
and JSON for structured docs (profile, plans, workouts).

Design:
- Single `fitness` tool with action parameter
- Atomic writes for all mutations
- No external dependencies (stdlib only)
"""

import json
import logging
import math
import os
import tempfile
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional

from hermes_constants import get_hermes_home
from hermes_time import now as _hermes_now
from utils import atomic_replace

logger = logging.getLogger(__name__)


def _fitness_dir() -> Path:
    return get_hermes_home() / "fitness"


def _secure_dir(path: Path):
    path.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(path, 0o700)
    except (OSError, NotImplementedError):
        pass


def _secure_file(path: Path):
    try:
        if path.exists():
            os.chmod(path, 0o600)
    except (OSError, NotImplementedError):
        pass


def _ensure_dirs():
    base = _fitness_dir()
    for sub in ("meals", "workouts", "weights", "water", "plans", "gamification", "history"):
        _secure_dir(base / sub)


def _write_json(path: Path, data: Any):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), suffix=".tmp", prefix=".fit_")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        atomic_replace(tmp, path)
        _secure_file(path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _read_json(path: Path, default: Any = None) -> Any:
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return default


def _append_jsonl(path: Path, record: Dict):
    path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(record, ensure_ascii=False) + "\n"
    with open(path, "a", encoding="utf-8") as f:
        f.write(line)
    _secure_file(path)


def _read_jsonl(path: Path) -> List[Dict]:
    if not path.exists():
        return []
    records = []
    try:
        for line in path.read_text(encoding="utf-8").strip().splitlines():
            line = line.strip()
            if line:
                records.append(json.loads(line))
    except (json.JSONDecodeError, OSError):
        pass
    return records


def _today_str() -> str:
    return _hermes_now().strftime("%Y-%m-%d")


def _now_time_str() -> str:
    return _hermes_now().strftime("%H:%M")


# ---------------------------------------------------------------------------
# Body calculations (inline, matching body_calc.py formulas)
# ---------------------------------------------------------------------------

def _calc_bmi(weight_kg: float, height_cm: float) -> Dict[str, Any]:
    h = height_cm / 100
    val = weight_kg / (h * h)
    if val < 18.5:
        cat = "Underweight"
    elif val < 25:
        cat = "Normal weight"
    elif val < 30:
        cat = "Overweight"
    else:
        cat = "Obese"
    return {"bmi": round(val, 1), "category": cat}


def _calc_tdee(weight_kg: float, height_cm: float, age: int,
               sex: str, activity_level: int) -> Dict[str, Any]:
    if sex.upper() == "M":
        bmr = 10 * weight_kg + 6.25 * height_cm - 5 * age + 5
    else:
        bmr = 10 * weight_kg + 6.25 * height_cm - 5 * age - 161

    multipliers = {1: 1.2, 2: 1.375, 3: 1.55, 4: 1.725, 5: 1.9}
    mult = multipliers.get(activity_level, 1.55)
    tdee = bmr * mult
    return {"bmr": round(bmr), "tdee": round(tdee), "multiplier": mult}


def _calc_macros(target_calories: float, goal: str) -> Dict[str, Any]:
    goal = goal.lower()
    if goal in ("cut", "lose", "deficit"):
        p, f, c = 0.40, 0.30, 0.30
    elif goal in ("bulk", "gain", "surplus"):
        p, f, c = 0.30, 0.25, 0.45
    else:
        p, f, c = 0.30, 0.30, 0.40

    return {
        "protein_g": round(target_calories * p / 4),
        "fat_g": round(target_calories * f / 9),
        "carbs_g": round(target_calories * c / 4),
    }


# ---------------------------------------------------------------------------
# Action handlers
# ---------------------------------------------------------------------------

def _action_setup_profile(args: Dict) -> str:
    _ensure_dirs()
    path = _fitness_dir() / "profile.json"

    height = args.get("height_cm")
    weight = args.get("weight_kg")
    age = args.get("age")
    sex = args.get("sex", "M")
    activity = args.get("activity_level", 3)
    goal = args.get("goal", "maintain")
    experience = args.get("experience", "beginner")
    equipment = args.get("equipment", [])
    available_days = args.get("available_days", [])
    diet_preference = args.get("diet_preference", "normal")

    if not all([height, weight, age]):
        return tool_error("height_cm, weight_kg, and age are required.")

    height = float(height)
    weight = float(weight)
    age = int(age)
    activity = int(activity)

    bmi_data = _calc_bmi(weight, height)
    tdee_data = _calc_tdee(weight, height, age, sex, activity)

    offsets = {"cut": -500, "lose": -500, "bulk": 300, "gain": 300, "recomp": -200}
    target_cal = tdee_data["tdee"] + offsets.get(goal.lower(), 0)
    macro_data = _calc_macros(target_cal, goal)

    now = _hermes_now().isoformat()
    existing = _read_json(path, {})

    profile = {
        **existing,
        "height_cm": height,
        "weight_kg": weight,
        "age": age,
        "sex": sex.upper(),
        "activity_level": activity,
        "goal": goal.lower(),
        "experience": experience,
        "bmi": bmi_data["bmi"],
        "bmi_category": bmi_data["category"],
        "bmr": tdee_data["bmr"],
        "tdee": tdee_data["tdee"],
        "target_calories": target_cal,
        "target_protein_g": macro_data["protein_g"],
        "target_fat_g": macro_data["fat_g"],
        "target_carbs_g": macro_data["carbs_g"],
        "equipment": equipment if equipment else existing.get("equipment", []),
        "available_days": available_days if available_days else existing.get("available_days", []),
        "diet_preference": diet_preference,
        "updated_at": now,
    }
    if "created_at" not in profile:
        profile["created_at"] = now

    _write_json(path, profile)
    return tool_result(success=True, message="Profile saved.", profile=profile)


def _action_get_profile(args: Dict) -> str:
    path = _fitness_dir() / "profile.json"
    profile = _read_json(path)
    if not profile:
        return tool_error("No profile set up yet. Use setup_profile first.")
    return tool_result(profile=profile)


def _action_log_meal(args: Dict) -> str:
    _ensure_dirs()
    name = args.get("name", "")
    calories = args.get("calories")
    if not name or calories is None:
        return tool_error("name and calories are required.")

    record = {
        "id": uuid.uuid4().hex[:8],
        "time": args.get("time", _now_time_str()),
        "name": name,
        "calories": float(calories),
        "protein": float(args.get("protein", 0)),
        "fat": float(args.get("fat", 0)),
        "carbs": float(args.get("carbs", 0)),
        "source": args.get("source", "text"),
    }

    date = args.get("date", _today_str())
    path = _fitness_dir() / "meals" / f"{date}.jsonl"
    _append_jsonl(path, record)

    _update_gamification("meal")

    today_meals = _read_jsonl(path)
    total_cal = sum(m.get("calories", 0) for m in today_meals)
    total_protein = sum(m.get("protein", 0) for m in today_meals)

    profile = _read_json(_fitness_dir() / "profile.json", {})
    target_cal = profile.get("target_calories", 0)

    return tool_result(
        success=True,
        message=f"Meal logged: {name} ({calories} kcal)",
        today_total_calories=round(total_cal),
        today_total_protein=round(total_protein),
        target_calories=target_cal,
        remaining_calories=round(target_cal - total_cal) if target_cal else None,
        meal_count=len(today_meals),
    )


def _action_log_workout(args: Dict) -> str:
    _ensure_dirs()
    exercises = args.get("exercises", [])
    if not exercises:
        return tool_error("exercises list is required.")

    tonnage = 0
    total_sets = 0
    for ex in exercises:
        for s in ex.get("sets", []):
            w = float(s.get("weight", 0))
            r = int(s.get("reps", 0))
            tonnage += w * r
            total_sets += 1

    date = args.get("date", _today_str())
    record = {
        "date": date,
        "plan_day": args.get("plan_day", ""),
        "exercises": exercises,
        "duration_min": args.get("duration_min", 0),
        "notes": args.get("notes", ""),
        "tonnage": round(tonnage),
        "total_sets": total_sets,
    }

    path = _fitness_dir() / "workouts" / f"{date}.json"
    _write_json(path, record)

    _update_gamification("workout")

    return tool_result(
        success=True,
        message=f"Workout logged: {len(exercises)} exercises, {total_sets} sets, {round(tonnage)} kg tonnage",
        workout=record,
    )


def _action_log_weight(args: Dict) -> str:
    _ensure_dirs()
    weight = args.get("weight_kg")
    if weight is None:
        return tool_error("weight_kg is required.")

    weight = float(weight)
    date = args.get("date", _today_str())

    record = {"date": date, "weight_kg": weight}
    path = _fitness_dir() / "weights" / "weights.jsonl"
    _append_jsonl(path, record)

    _update_gamification("weight")

    profile_path = _fitness_dir() / "profile.json"
    profile = _read_json(profile_path, {})
    if profile:
        profile["weight_kg"] = weight
        profile["updated_at"] = _hermes_now().isoformat()
        _write_json(profile_path, profile)

    all_weights = _read_jsonl(path)
    prev = all_weights[-2] if len(all_weights) >= 2 else None
    change = round(weight - prev["weight_kg"], 1) if prev else None

    recent = [w["weight_kg"] for w in all_weights[-7:]]
    avg_7d = round(sum(recent) / len(recent), 1) if recent else weight

    return tool_result(
        success=True,
        message=f"Weight logged: {weight} kg",
        weight_kg=weight,
        change_from_last=change,
        avg_7d=avg_7d,
        total_records=len(all_weights),
    )


def _action_log_water(args: Dict) -> str:
    _ensure_dirs()
    ml = args.get("ml")
    if ml is None:
        return tool_error("ml is required.")

    ml = int(ml)
    date = _today_str()
    path = _fitness_dir() / "water" / f"{date}.json"

    data = _read_json(path, {"target_ml": 2000, "entries": [], "total_ml": 0})
    data["entries"].append({"time": _now_time_str(), "ml": ml})
    data["total_ml"] = sum(e["ml"] for e in data["entries"])

    _write_json(path, data)

    return tool_result(
        success=True,
        message=f"Water logged: {ml} ml",
        total_ml=data["total_ml"],
        target_ml=data["target_ml"],
        remaining_ml=max(0, data["target_ml"] - data["total_ml"]),
    )


def _action_get_today(args: Dict) -> str:
    date = args.get("date", _today_str())
    base = _fitness_dir()

    meals = _read_jsonl(base / "meals" / f"{date}.jsonl")
    total_cal = sum(m.get("calories", 0) for m in meals)
    total_protein = sum(m.get("protein", 0) for m in meals)
    total_fat = sum(m.get("fat", 0) for m in meals)
    total_carbs = sum(m.get("carbs", 0) for m in meals)

    workout = _read_json(base / "workouts" / f"{date}.json")
    water = _read_json(base / "water" / f"{date}.json", {"total_ml": 0, "target_ml": 2000})
    profile = _read_json(base / "profile.json", {})

    target_cal = profile.get("target_calories", 0)
    target_protein = profile.get("target_protein_g", 0)
    target_fat = profile.get("target_fat_g", 0)
    target_carbs = profile.get("target_carbs_g", 0)

    weights = _read_jsonl(base / "weights" / "weights.jsonl")
    today_weight = None
    for w in reversed(weights):
        if w.get("date") == date:
            today_weight = w["weight_kg"]
            break

    gamification = _read_json(base / "gamification" / "progress.json", {})

    return tool_result(
        date=date,
        meals={
            "count": len(meals),
            "items": meals,
            "total_calories": round(total_cal),
            "total_protein": round(total_protein),
            "total_fat": round(total_fat),
            "total_carbs": round(total_carbs),
            "target_calories": target_cal,
            "target_protein": target_protein,
            "target_fat": target_fat,
            "target_carbs": target_carbs,
            "remaining_calories": round(target_cal - total_cal) if target_cal else None,
        },
        workout=workout,
        water=water,
        weight_kg=today_weight,
        streak=gamification.get("streak_current", 0),
        exp=gamification.get("exp", 0),
        level=gamification.get("level", 1),
    )


def _action_get_stats(args: Dict) -> str:
    days = int(args.get("days", 7))
    base = _fitness_dir()
    now = _hermes_now()

    total_cal_list = []
    total_protein_list = []
    workout_days = 0
    total_tonnage = 0

    for i in range(days):
        d = (now - timedelta(days=i)).strftime("%Y-%m-%d")

        meals = _read_jsonl(base / "meals" / f"{d}.jsonl")
        if meals:
            total_cal_list.append(sum(m.get("calories", 0) for m in meals))
            total_protein_list.append(sum(m.get("protein", 0) for m in meals))

        workout = _read_json(base / "workouts" / f"{d}.json")
        if workout:
            workout_days += 1
            total_tonnage += workout.get("tonnage", 0)

    weights = _read_jsonl(base / "weights" / "weights.jsonl")
    cutoff = (now - timedelta(days=days)).strftime("%Y-%m-%d")
    recent_weights = [w for w in weights if w.get("date", "") >= cutoff]

    weight_change = None
    if len(recent_weights) >= 2:
        weight_change = round(recent_weights[-1]["weight_kg"] - recent_weights[0]["weight_kg"], 1)

    avg_cal = round(sum(total_cal_list) / len(total_cal_list)) if total_cal_list else 0
    avg_protein = round(sum(total_protein_list) / len(total_protein_list)) if total_protein_list else 0

    profile = _read_json(base / "profile.json", {})

    return tool_result(
        period_days=days,
        avg_daily_calories=avg_cal,
        avg_daily_protein=avg_protein,
        target_calories=profile.get("target_calories", 0),
        workout_days=workout_days,
        total_tonnage=round(total_tonnage),
        weight_change_kg=weight_change,
        weight_records=len(recent_weights),
        calorie_log_days=len(total_cal_list),
    )


def _action_get_streak(args: Dict) -> str:
    gamification = _read_json(_fitness_dir() / "gamification" / "progress.json", {})
    return tool_result(
        streak_current=gamification.get("streak_current", 0),
        streak_best=gamification.get("streak_best", 0),
        total_days=gamification.get("total_days", 0),
        exp=gamification.get("exp", 0),
        level=gamification.get("level", 1),
        badges=gamification.get("badges", []),
    )


def _action_get_plan(args: Dict) -> str:
    plan = _read_json(_fitness_dir() / "plans" / "current_plan.json")
    if not plan:
        return tool_error("No training plan set yet. Use save_plan to create one.")
    return tool_result(plan=plan)


def _action_save_plan(args: Dict) -> str:
    _ensure_dirs()
    plan = args.get("plan")
    if not plan:
        return tool_error("plan (JSON object) is required.")

    plan["updated_at"] = _hermes_now().isoformat()
    if "created_at" not in plan:
        plan["created_at"] = plan["updated_at"]

    path = _fitness_dir() / "plans" / "current_plan.json"
    _write_json(path, plan)
    return tool_result(success=True, message="Training plan saved.")


# ---------------------------------------------------------------------------
# Reminder system (cron jobs)
# ---------------------------------------------------------------------------

_FITNESS_JOB_PREFIX = "fitcoach_"

_REMINDER_DEFS = [
    {
        "id": "morning",
        "name": "fitcoach_morning_briefing",
        "schedule": "30 7 * * *",
        "prompt": (
            "You are the user's fitness coach. Read their fitness profile and today's training plan "
            "using the fitness tool (get_profile, get_plan, get_today). Generate a morning briefing:\n"
            "1. Greet them and mention their streak day count\n"
            "2. Show today's training plan (if it's a training day)\n"
            "3. Show calorie and protein targets\n"
            "4. Briefly review yesterday's totals (use get_today with yesterday's date)\n"
            "5. Remind them to weigh in\n"
            "Keep it concise, warm, and motivating. Use casual Chinese."
        ),
        "description": "Morning briefing with today's plan and yesterday's review (7:30)",
    },
    {
        "id": "lunch",
        "name": "fitcoach_lunch_reminder",
        "schedule": "0 12 * * 1-5",
        "prompt": (
            "You are the user's fitness coach. Remind them to log their lunch. "
            "Use the fitness tool (get_today) to check how many calories they've consumed so far. "
            "Tell them their remaining calorie budget. Suggest they take a photo of their meal "
            "or describe it. Keep it brief (2-3 sentences). Use casual Chinese."
        ),
        "description": "Lunch logging reminder, weekdays only (12:00)",
    },
    {
        "id": "dinner",
        "name": "fitcoach_dinner_reminder",
        "schedule": "30 18 * * *",
        "prompt": (
            "You are the user's fitness coach. Remind them to log dinner. "
            "Use the fitness tool (get_today) to show current calorie/protein intake and remaining budget. "
            "If protein is low, suggest high-protein dinner options. "
            "Keep it brief. Use casual Chinese."
        ),
        "description": "Dinner logging reminder with macro check (18:30)",
    },
    {
        "id": "evening_summary",
        "name": "fitcoach_evening_summary",
        "schedule": "30 21 * * *",
        "prompt": (
            "You are the user's fitness coach. Generate an evening summary report.\n"
            "Use the fitness tool:\n"
            "1. get_today - for today's meals, workout, water, weight\n"
            "2. get_profile - for targets\n"
            "3. get_streak - for streak and badges\n\n"
            "Report format:\n"
            "- Meal breakdown (breakfast/lunch/dinner/snacks with calories)\n"
            "- Total calories vs target (with percentage)\n"
            "- Protein vs target\n"
            "- Workout summary (if done): exercises, tonnage\n"
            "- Water intake vs target\n"
            "- Weight (if logged today) with 7-day average\n"
            "- One motivational comment based on how they did\n\n"
            "If calories or protein are significantly under/over, give specific advice. "
            "Use casual Chinese. Be encouraging but honest."
        ),
        "description": "Daily evening summary report (21:30)",
    },
    {
        "id": "water_am",
        "name": "fitcoach_water_morning",
        "schedule": "0 10 * * *",
        "prompt": (
            "You are the user's fitness coach. Quick water intake reminder. "
            "Use fitness tool (get_today) to check water progress. "
            "Report: current intake / 2000ml target. "
            "One short encouraging sentence. Use casual Chinese."
        ),
        "description": "Morning water reminder (10:00)",
    },
    {
        "id": "water_pm",
        "name": "fitcoach_water_afternoon",
        "schedule": "0 15 * * *",
        "prompt": (
            "You are the user's fitness coach. Afternoon water and snack reminder. "
            "Use fitness tool (get_today) to check water progress and calorie intake. "
            "Remind them to drink water. If they have calorie budget left, suggest a healthy snack. "
            "Warn about high-calorie afternoon tea temptations. "
            "Keep it to 2-3 sentences. Use casual Chinese."
        ),
        "description": "Afternoon water reminder + snack warning (15:00)",
    },
    {
        "id": "weekly_report",
        "name": "fitcoach_weekly_report",
        "schedule": "0 20 * * 0",
        "prompt": (
            "You are the user's fitness coach. Generate a comprehensive weekly report.\n"
            "Use the fitness tool:\n"
            "1. get_stats with days=7\n"
            "2. get_profile for targets\n"
            "3. get_streak for streak and level\n\n"
            "Report should include:\n"
            "- Weight change this week (current vs 7 days ago)\n"
            "- Average daily calories vs target\n"
            "- Average daily protein\n"
            "- Workout frequency (X/Y planned days)\n"
            "- Total training tonnage\n"
            "- Streak status and EXP earned\n"
            "- Assessment: is weight change on track for their goal?\n"
            "  - Cut: ideal 0.5-1% body weight loss per week\n"
            "  - Bulk: ideal 0.25-0.5% gain per week\n"
            "- 1-2 specific suggestions for next week\n"
            "- If weight stalled >2 weeks: suggest calorie adjustment\n\n"
            "Use casual Chinese. Be analytical but encouraging."
        ),
        "description": "Weekly progress report with trend analysis (Sunday 20:00)",
    },
]


def _get_fitness_job_ids() -> Dict[str, str]:
    """Return {reminder_id: cron_job_id} for all active fitness cron jobs."""
    path = _fitness_dir() / "reminders.json"
    return _read_json(path, {})


def _save_fitness_job_ids(mapping: Dict[str, str]):
    _ensure_dirs()
    path = _fitness_dir() / "reminders.json"
    _write_json(path, mapping)


def _action_setup_reminders(args: Dict) -> str:
    _ensure_dirs()

    from cron.jobs import create_job, get_job

    deliver = args.get("deliver", "origin")
    only = args.get("reminders")

    existing = _get_fitness_job_ids()
    created = []
    skipped = []

    for rdef in _REMINDER_DEFS:
        rid = rdef["id"]

        if only and rid not in only:
            continue

        if rid in existing:
            job = get_job(existing[rid])
            if job and job.get("enabled", True):
                skipped.append({"id": rid, "name": rdef["name"], "reason": "already exists"})
                continue

        job = create_job(
            prompt=rdef["prompt"],
            schedule=rdef["schedule"],
            name=rdef["name"],
            deliver=deliver,
            skills=["fitcoach"],
            enabled_toolsets=["fitness", "web", "vision"],
        )
        existing[rid] = job["id"]
        created.append({
            "id": rid,
            "job_id": job["id"],
            "name": rdef["name"],
            "schedule": rdef["schedule"],
            "description": rdef["description"],
        })

    _save_fitness_job_ids(existing)

    return tool_result(
        success=True,
        message=f"Created {len(created)} reminder(s), skipped {len(skipped)}.",
        created=created,
        skipped=skipped,
        total_active=len(existing),
    )


def _action_list_reminders(args: Dict) -> str:
    from cron.jobs import get_job

    existing = _get_fitness_job_ids()
    reminders = []

    for rid, job_id in existing.items():
        job = get_job(job_id)
        rdef = next((r for r in _REMINDER_DEFS if r["id"] == rid), None)

        reminders.append({
            "id": rid,
            "job_id": job_id,
            "name": rdef["name"] if rdef else rid,
            "description": rdef["description"] if rdef else "",
            "schedule": rdef["schedule"] if rdef else "",
            "enabled": job.get("enabled", False) if job else False,
            "state": job.get("state", "unknown") if job else "deleted",
            "last_run_at": job.get("last_run_at") if job else None,
            "last_status": job.get("last_status") if job else None,
            "next_run_at": job.get("next_run_at") if job else None,
        })

    return tool_result(
        count=len(reminders),
        reminders=reminders,
        available_types=[r["id"] for r in _REMINDER_DEFS],
    )


def _action_remove_reminders(args: Dict) -> str:
    from cron.jobs import remove_job

    only = args.get("reminders")
    existing = _get_fitness_job_ids()
    removed = []

    targets = list(only) if only else list(existing.keys())

    for rid in targets:
        job_id = existing.pop(rid, None)
        if job_id:
            remove_job(job_id)
            removed.append({"id": rid, "job_id": job_id})

    _save_fitness_job_ids(existing)

    return tool_result(
        success=True,
        message=f"Removed {len(removed)} reminder(s).",
        removed=removed,
        remaining=len(existing),
    )



_EXP_REWARDS = {"meal": 5, "workout": 20, "weight": 5, "water": 2}
_LEVEL_THRESHOLDS = [0, 100, 300, 600, 1000, 2000, 4000]
_BADGE_RULES = {
    "first_workout": lambda g: g.get("total_workouts", 0) >= 1,
    "first_meal_log": lambda g: g.get("total_meals", 0) >= 1,
    "7_day_streak": lambda g: g.get("streak_best", 0) >= 7,
    "30_day_streak": lambda g: g.get("streak_best", 0) >= 30,
    "100_workouts": lambda g: g.get("total_workouts", 0) >= 100,
}


def _update_gamification(action_type: str):
    _ensure_dirs()
    path = _fitness_dir() / "gamification" / "progress.json"
    g = _read_json(path, {
        "exp": 0, "level": 1,
        "streak_current": 0, "streak_best": 0,
        "total_days": 0, "total_workouts": 0, "total_meals": 0,
        "badges": [], "last_active_date": "",
    })

    today = _today_str()
    exp_gain = _EXP_REWARDS.get(action_type, 0)
    g["exp"] = g.get("exp", 0) + exp_gain

    if action_type == "workout":
        g["total_workouts"] = g.get("total_workouts", 0) + 1
    elif action_type == "meal":
        g["total_meals"] = g.get("total_meals", 0) + 1

    last_date = g.get("last_active_date", "")
    if today != last_date:
        yesterday = (_hermes_now() - timedelta(days=1)).strftime("%Y-%m-%d")
        if last_date == yesterday:
            g["streak_current"] = g.get("streak_current", 0) + 1
        elif last_date != today:
            g["streak_current"] = 1
        g["total_days"] = g.get("total_days", 0) + 1
        g["last_active_date"] = today

        streak_bonus = g["streak_current"] * 5
        g["exp"] += streak_bonus

    g["streak_best"] = max(g.get("streak_best", 0), g.get("streak_current", 0))

    level = 1
    for i, threshold in enumerate(_LEVEL_THRESHOLDS):
        if g["exp"] >= threshold:
            level = i + 1
    g["level"] = level

    badges = g.get("badges", [])
    for badge_id, check_fn in _BADGE_RULES.items():
        if badge_id not in badges and check_fn(g):
            badges.append(badge_id)
    g["badges"] = badges

    _write_json(path, g)


# ---------------------------------------------------------------------------
# Main dispatcher
# ---------------------------------------------------------------------------

_ACTION_MAP = {
    "setup_profile": _action_setup_profile,
    "get_profile": _action_get_profile,
    "log_meal": _action_log_meal,
    "log_workout": _action_log_workout,
    "log_weight": _action_log_weight,
    "log_water": _action_log_water,
    "get_today": _action_get_today,
    "get_stats": _action_get_stats,
    "get_streak": _action_get_streak,
    "get_plan": _action_get_plan,
    "save_plan": _action_save_plan,
    "setup_reminders": _action_setup_reminders,
    "list_reminders": _action_list_reminders,
    "remove_reminders": _action_remove_reminders,
}


def fitness_tool(action: str = "", **kwargs) -> str:
    if not action:
        return tool_error("action is required.")
    handler = _ACTION_MAP.get(action)
    if not handler:
        return tool_error(f"Unknown action '{action}'. Available: {', '.join(sorted(_ACTION_MAP))}")
    return handler(kwargs)


def check_fitness_requirements() -> bool:
    return True


# ---------------------------------------------------------------------------
# Schema
# ---------------------------------------------------------------------------

FITNESS_SCHEMA = {
    "name": "fitness",
    "description": (
        "Track fitness and nutrition data. Log meals, workouts, weight, and water intake. "
        "Get daily summaries, multi-day statistics, training plans, and streak/badge progress.\n\n"
        "ACTIONS:\n"
        "- setup_profile: Set user body data and goals (height_cm, weight_kg, age, sex, "
        "activity_level 1-5, goal: cut/bulk/maintain/recomp, experience, equipment[], available_days[])\n"
        "- get_profile: Read current profile\n"
        "- log_meal: Record a meal (name, calories, protein, fat, carbs, source: photo/text/usda)\n"
        "- log_workout: Record exercises (exercises: [{name, sets: [{weight, reps}]}], duration_min)\n"
        "- log_weight: Record weight (weight_kg)\n"
        "- log_water: Record water intake (ml)\n"
        "- get_today: Get today's full summary (meals, workout, water, weight)\n"
        "- get_stats: Get multi-day statistics (days: default 7)\n"
        "- get_streak: Get streak, EXP, level, badges\n"
        "- get_plan: Get current training plan\n"
        "- save_plan: Save training plan (plan: JSON object with weekly schedule)\n"
        "- setup_reminders: Create cron jobs for fitness reminders (deliver: origin/local/platform, "
        "reminders: optional list of specific types to create)\n"
        "- list_reminders: List all active fitness reminders and their status\n"
        "- remove_reminders: Remove fitness reminders (reminders: optional list of types to remove)\n\n"
        "Available reminder types: morning, lunch, dinner, evening_summary, water_am, water_pm, weekly_report\n\n"
        "All data persists across sessions in ~/.hermes/fitness/."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "action": {
                "type": "string",
                "enum": [
                    "setup_profile", "get_profile",
                    "log_meal", "log_workout", "log_weight", "log_water",
                    "get_today", "get_stats", "get_streak",
                    "get_plan", "save_plan",
                    "setup_reminders", "list_reminders", "remove_reminders",
                ],
                "description": "The action to perform.",
            },
            "height_cm": {"type": "number", "description": "Height in cm (setup_profile)"},
            "weight_kg": {"type": "number", "description": "Weight in kg (setup_profile, log_weight)"},
            "age": {"type": "integer", "description": "Age in years (setup_profile)"},
            "sex": {"type": "string", "enum": ["M", "F"], "description": "Biological sex (setup_profile)"},
            "activity_level": {
                "type": "integer", "minimum": 1, "maximum": 5,
                "description": "1=sedentary, 2=light, 3=moderate, 4=very active, 5=extreme (setup_profile)",
            },
            "goal": {
                "type": "string", "enum": ["cut", "bulk", "maintain", "recomp"],
                "description": "Fitness goal (setup_profile)",
            },
            "experience": {
                "type": "string", "enum": ["beginner", "intermediate", "advanced"],
                "description": "Training experience (setup_profile)",
            },
            "equipment": {
                "type": "array", "items": {"type": "string"},
                "description": "Available equipment (setup_profile)",
            },
            "available_days": {
                "type": "array", "items": {"type": "string"},
                "description": "Training days, e.g. ['mon','wed','fri'] (setup_profile)",
            },
            "diet_preference": {
                "type": "string",
                "description": "Diet type: normal/vegetarian/keto/low_carb/mediterranean (setup_profile)",
            },
            "name": {"type": "string", "description": "Food name (log_meal)"},
            "calories": {"type": "number", "description": "Calories in kcal (log_meal)"},
            "protein": {"type": "number", "description": "Protein in grams (log_meal)"},
            "fat": {"type": "number", "description": "Fat in grams (log_meal)"},
            "carbs": {"type": "number", "description": "Carbs in grams (log_meal)"},
            "source": {
                "type": "string", "enum": ["photo", "text", "usda"],
                "description": "How the meal was logged (log_meal)",
            },
            "time": {"type": "string", "description": "Time HH:MM (log_meal)"},
            "exercises": {
                "type": "array",
                "description": "Exercise list (log_workout)",
                "items": {
                    "type": "object",
                    "properties": {
                        "name": {"type": "string"},
                        "wger_id": {"type": "integer"},
                        "sets": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "weight": {"type": "number"},
                                    "reps": {"type": "integer"},
                                },
                            },
                        },
                    },
                },
            },
            "duration_min": {"type": "integer", "description": "Workout duration in minutes (log_workout)"},
            "plan_day": {"type": "string", "description": "Plan day label e.g. 'push' (log_workout)"},
            "notes": {"type": "string", "description": "Notes (log_workout)"},
            "ml": {"type": "integer", "description": "Water amount in ml (log_water)"},
            "days": {"type": "integer", "description": "Period in days for stats (get_stats, default 7)"},
            "date": {"type": "string", "description": "Date YYYY-MM-DD (optional override for log actions, get_today)"},
            "plan": {"type": "object", "description": "Training plan JSON (save_plan)"},
            "deliver": {
                "type": "string",
                "description": "Delivery target for reminders: origin (reply to chat), local, or platform name (setup_reminders)",
            },
            "reminders": {
                "type": "array", "items": {"type": "string"},
                "description": "Specific reminder types to create/remove. Omit for all. "
                "Types: morning, lunch, dinner, evening_summary, water_am, water_pm, weekly_report",
            },
        },
        "required": ["action"],
    },
}


# ---------------------------------------------------------------------------
# Registry
# ---------------------------------------------------------------------------

from tools.registry import registry, tool_error, tool_result

registry.register(
    name="fitness",
    toolset="fitness",
    schema=FITNESS_SCHEMA,
    handler=lambda args, **kw: fitness_tool(
        action=args.get("action", ""),
        **{k: v for k, v in args.items() if k != "action"},
    ),
    check_fn=check_fitness_requirements,
    emoji="",
)
