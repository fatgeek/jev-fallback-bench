#!/data/data/com.termux/files/usr/bin/bash
# Run the whole screen-read -> LLM -> tap loop on the phone, inside Termux (install Termux from F-Droid or its GitHub releases).
# The phone screenshots and taps itself through its own wireless debugging, over localhost.
# Copy src/*.py, this script, your questions file (questions.jsonl) and the rendered images' folder to ~/trivia first,
# and the images themselves to /storage/emulated/0/trivia-sim (or set PHONE_IMG_DIR).
#
# One-time steps you do by hand on the phone:
#   1. Developer options > Wireless debugging > on. Tap "Pair device with pairing code".
#   2. In Termux:  adb pair 127.0.0.1:<pairing port> <code>      (split screen helps: the code dialog must stay open)
#   3. Put the API keys in ~/trivia/keys/ (not done by this script):
#        ~/trivia/keys/jev            the Jev key on one line
#        ~/trivia/keys/openrouter.env OPENROUTER_API_KEY=...
#      then: chmod 600 ~/trivia/keys/*
# Then:  bash ~/trivia/termux_setup.sh <wireless debugging port shown on that screen>
set -euo pipefail
PORT=${1:?usage: termux_setup.sh <wireless debugging port>}
pkg install -y python python-pillow tesseract android-tools
adb connect "127.0.0.1:$PORT"
adb -s "127.0.0.1:$PORT" get-state  # fails here if pairing didn't take
cat > ~/trivia/env.sh <<EOF
export ADB_CMD="adb -s 127.0.0.1:$PORT" TRIVIA_RAW=1
export TRIVIA_OUT=\$HOME/trivia/out TRIVIA_QFILE=\$HOME/trivia/questions.jsonl
export JEV_KEY_FILE=\$HOME/trivia/keys/jev OPENROUTER_ENV=\$HOME/trivia/keys/openrouter.env
# 1 = ask Gemini alongside Jev on every clue (fastest, as in phone run 2; one paid backup call per clue).
# 0 = ask Gemini only when Jev is unsure or slow (about 23% of clues in the clean-text replay).
export TRIVIA_EAGER=1
EOF
mkdir -p ~/trivia/out
echo "Ready. Run:  source ~/trivia/env.sh && python3 -I ~/trivia/phone_loop.py sim"  # all questions in questions.jsonl
