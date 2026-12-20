"""Run the TH6 dashboard and command API with the TH7 rule enabled."""

from pathlib import Path
import sys

from rule.rule_engine import RuleEngine


if __name__ == "__main__":
    root = Path(__file__).resolve().parent
    sys.path.insert(0, str(root.parent / "TH6"))
    from api.server import main

    main(RuleEngine, default_log=root / "decision_log.txt")
