# Claude Code: quantile rank evidence audit

Verify explicit finite unweighted sample quantile claims with exact rational nearest-rank or type-7 interpolation, full tie bounds, and declared precision/rounding. Python 3.10+ standard library, POSIX Linux/macOS/WSL, no dependencies or network calls; immutable input.

```sh
git clone https://github.com/3more102/claude-skill-quantile-rank-evidence-audit.git
cd claude-skill-quantile-rank-evidence-audit
python3 .claude/skills/quantile-rank-evidence-audit/scripts/audit.py .claude/skills/quantile-rank-evidence-audit/examples/pass.json
python3 -m unittest discover -s tests
```

Open this repository in Claude Code, or install into the personal skills directory without replacing an existing skill:

```sh
name=quantile-rank-evidence-audit
mkdir -p "$HOME/.claude/skills"
dest="$HOME/.claude/skills/$name"
if mkdir "$dest"; then
  cp -R ".claude/skills/$name/." "$dest/"
else
  printf '%s\n' "Destination not created; existing skill not changed" >&2
fi
```

Invoke `/quantile-rank-evidence-audit` or ask Claude Code to review admitted order-statistic evidence. See [official Claude Code skill documentation](https://code.claude.com/docs/en/skills). Examples are synthetic only, and real data remains local unless sharing is authorized. Exit PASS0, FAIL1, REVIEW2, INVALID3. The tool audits declared arithmetic, not population inference or missing method selection. Local CLI tests run; no live Claude Code invocation tested.
