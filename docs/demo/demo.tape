# docs/demo.gif: seed 8 replayed in buggy mode, then with Fix A.
# Real output of `make replay`; nothing typed in the recording is a result.
#
# Re-record from the repo root (Docker; no network needed after the build):
#   docker build -t raceproof-vhs docs/demo
#   docker run --rm -v "$PWD:/vhs" raceproof-vhs docs/demo/demo.tape
#
# Hidden setup: copy the repo (without the host's .venv and .git) to /tmp
# and create a stdlib-only venv there. The simulator imports nothing outside
# the standard library, so `make replay` needs no installed packages.

Output docs/demo.gif

Set Shell "bash"
Set FontSize 14
Set Width 1240
Set Height 720
Set Padding 18
Set TypingSpeed 35ms
Set Framerate 20

Hide
Type "mkdir -p /tmp/raceproof && tar -C /vhs --exclude=./.venv --exclude=./.git -cf - . | tar -C /tmp/raceproof -xf - && cd /tmp/raceproof && python3.12 -m venv --without-pip .venv && export PYTHONPATH=$PWD/src PS1='$ ' && clear"
Enter
Sleep 2s
Show

Type "# Buggy: one-time check at pass start, age-only cleanup"
Enter
Type 'make replay SEED=8 ARGS="--tail 8"'
Enter
Sleep 4s
Type "# I1 = an endpoint resolves to no IPs; ep-1 is stuck on deleted plan 7"
Enter
Sleep 3s

Type "# Same seed with Fix A: conditional write, checked at write time"
Enter
Type 'make replay SEED=8 ARGS="--fixes A --tail 8"'
Enter
Sleep 6s
