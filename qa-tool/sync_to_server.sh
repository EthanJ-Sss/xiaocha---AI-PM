#!/bin/bash
# sync_to_server.sh - Sync SBT data + daily digest to remote server
# Cron: 0 10 * * * (每天早上10点)

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
TS="[$(date '+%Y-%m-%d %H:%M:%S')]"

SERVER="ubuntu@43.173.170.5"
SERVER_PASS="MTc1MjA0NDQ0MQ"
REMOTE_SBT="/home/ubuntu/sbt-data"
SBT_ROOT="/Users/wuyang.zhang/Perforce/wuyang.zhang_QW4MVV3Q9G_8727/DayDream/Branches/SBT"
DIGEST_FILE="$SBT_ROOT/daily_digest.json"

export P4PORT="10.21.100.166:1666"
export P4USER="wuyang.zhang"
export P4CLIENT="wuyang.zhang_QW4MVV3Q9G_8727"
export P4CHARSET="auto"
export PATH="/opt/homebrew/bin:$PATH"
export COMPASS_API_KEY="48e923df74cb1351f6d7aa0fd174c346f0c437a2a5c5d63986e6ca91077c812d"
export LLM_BASE_URL="https://compass.llm.shopee.io/compass-api/v1"
export LLM_MODEL="claude-sonnet-4-6"

echo "$TS Starting sync..."

# 1. P4 sync
echo "$TS [1/4] P4 sync..."
p4 sync "$SBT_ROOT/Features/..." > /dev/null 2>&1 || true

# 2. Generate daily digest (yesterday's changelists + LLM summary)
echo "$TS [2/5] Generating daily digest..."
python3 "$SCRIPT_DIR/generate_digest.py" "$DIGEST_FILE"

# 2.5. Generate/update knowledge graph
echo "$TS [2.5/5] Generating knowledge graph..."
python3 "$SCRIPT_DIR/generate_knowledge_graph.py" --sbt-root "$SBT_ROOT" --language zh 2>&1 | tail -20 || echo "$TS Knowledge graph generation failed (non-fatal)"

# 3. Rsync all data to server
echo "$TS [3/5] Rsyncing to server..."
SSH_OPTS="-o StrictHostKeyChecking=no"
sshpass -p "$SERVER_PASS" ssh $SSH_OPTS $SERVER "mkdir -p $REMOTE_SBT/{Client/Assets/Scripts/{DayDream,GCommon},Client/Assets/Resources/Config,Server,Config,AIDocs,Features}" 2>/dev/null

# Features + AIDocs (md only)
sshpass -p "$SERVER_PASS" rsync -az --delete --include='*/' --include='*.md' --exclude='*' -e "ssh $SSH_OPTS" "$SBT_ROOT/Features/" "$SERVER:$REMOTE_SBT/Features/" 2>/dev/null
sshpass -p "$SERVER_PASS" rsync -az --delete --include='*/' --include='*.md' --exclude='*' -e "ssh $SSH_OPTS" "$SBT_ROOT/AIDocs/" "$SERVER:$REMOTE_SBT/AIDocs/" 2>/dev/null

# C# source via tar
cd "$SBT_ROOT"
find Client/Assets/Scripts/DayDream -name "*.cs" ! -name "*.meta" 2>/dev/null | tar cf - -T - 2>/dev/null | sshpass -p "$SERVER_PASS" ssh $SSH_OPTS $SERVER "cd $REMOTE_SBT && tar xf -" 2>/dev/null
find Client/Assets/Scripts/GCommon -name "*.cs" ! -name "*.meta" 2>/dev/null | tar cf - -T - 2>/dev/null | sshpass -p "$SERVER_PASS" ssh $SSH_OPTS $SERVER "cd $REMOTE_SBT && tar xf -" 2>/dev/null
cd "$OLDPWD"

# Go + CSV + CLAUDE.md
sshpass -p "$SERVER_PASS" rsync -az --delete --include='*/' --include='*.go' --include='*.mod' --include='*.sum' --exclude='vendor/' --exclude='*' -e "ssh $SSH_OPTS" "$SBT_ROOT/Server/" "$SERVER:$REMOTE_SBT/Server/" 2>/dev/null
sshpass -p "$SERVER_PASS" rsync -az --include='*.csv' --exclude='*' -e "ssh $SSH_OPTS" "$SBT_ROOT/Config/" "$SERVER:$REMOTE_SBT/Config/" 2>/dev/null
sshpass -p "$SERVER_PASS" rsync -az --include='*.csv' --exclude='*' -e "ssh $SSH_OPTS" "$SBT_ROOT/Client/Assets/Resources/Config/" "$SERVER:$REMOTE_SBT/Client/Assets/Resources/Config/" 2>/dev/null
sshpass -p "$SERVER_PASS" scp $SSH_OPTS "$SBT_ROOT/Client/CLAUDE.md" "$SERVER:$REMOTE_SBT/Client/CLAUDE.md" 2>/dev/null
sshpass -p "$SERVER_PASS" scp $SSH_OPTS "$SBT_ROOT/Server/CLAUDE.md" "$SERVER:$REMOTE_SBT/Server/CLAUDE.md" 2>/dev/null

# Upload daily digest
sshpass -p "$SERVER_PASS" scp $SSH_OPTS "$DIGEST_FILE" "$SERVER:$REMOTE_SBT/daily_digest.json" 2>/dev/null

# Upload knowledge graph
KG_FILE="$SBT_ROOT/.understand-anything/knowledge-graph.json"
if [ -f "$KG_FILE" ]; then
    sshpass -p "$SERVER_PASS" scp $SSH_OPTS "$KG_FILE" "$SERVER:$REMOTE_SBT/knowledge-graph.json" 2>/dev/null
    echo "$TS Uploaded knowledge graph"
fi

# 4. Restart service
echo "$TS [4/5] Restarting service..."
sshpass -p "$SERVER_PASS" ssh $SSH_OPTS $SERVER "sudo systemctl restart qa-tool" 2>/dev/null

echo "$TS Done."
