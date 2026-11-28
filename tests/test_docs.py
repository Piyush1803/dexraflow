"""What the README and the docs promise must be true."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PAGES = [ROOT / "README.md", *sorted((ROOT / "docs").rglob("*.md")),
         *(ROOT / n for n in ("CONNECTORS.md", "CONTRIBUTING.md", "ROADMAP.md", "TROUBLESHOOTING.md", "AGENTS.md", "SECURITY.md"))]


def section(text: str, heading: str) -> str:
    return text.split(f"## {heading}\n", 1)[1].split("\n## ", 1)[0].strip()


def test_the_readme_says_the_hosted_version_is_planned_not_that_it_exists():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert section(readme, "Hosted version") == "A hosted version is planned. Contact us for early access at dexraflow.com."


def test_no_page_claims_a_hosted_version_or_a_live_dashboard_exists():
    claim = re.compile(r"live dashboard|hosted dashboard|offers a hosted|our hosted|the hosted version (is|has|includes|comes)|"
                       r"sign up for the hosted|hosted version with|in the dashboard|open the dashboard", re.I)
    for page in PAGES:
        text = page.read_text(encoding="utf-8")
        found = [m.group(0) for m in claim.finditer(text)]
        assert found == [], f"{page.name} claims something that does not exist yet: {found}"
        for line in text.splitlines():
            if re.search(r"hosted version", line, re.I) and not line.startswith("#"):
                assert "planned" in line, f"{page.name}: {line.strip()}"
