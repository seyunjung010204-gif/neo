"""스킬(작업 모드) 만들기·검증·묶기 도구 — Studio run_python 과 터미널에서 같이 쓴다.

    from skilltool import create_skill, validate, package, list_skills
    create_skill("meeting-notes", "회의 메모를 ... 할 때 사용한다.", body_markdown,
                 references={"template.md": "..."}, scripts={"fill.py": "..."})

스킬은 ~/.claude-local/skills/<이름>/SKILL.md 에 저장되고, Studio 모드 목록과
터미널(claude-doc 등) 양쪽에서 바로 쓰인다.
"""
import re
import sys
import zipfile
from pathlib import Path

SKILLS = Path.home() / ".claude-local" / "skills"
SCRIPTS = SKILLS / "skill-creator" / "scripts"
OUT = Path.home() / "local-claude" / "workspace"

sys.path.insert(0, str(SCRIPTS))
from quick_validate import validate_skill  # noqa: E402


def _slug(name):
    s = re.sub(r"[^a-z0-9-]+", "-", name.strip().lower()).strip("-")
    return re.sub(r"-{2,}", "-", s)[:64]


def create_skill(name, description, body, references=None, scripts=None, assets=None, overwrite=False):
    """SKILL.md 와 부가 파일을 만들고 바로 검증한다. 성공하면 스킬 폴더 경로를 돌려준다.

    name: 영어 소문자-하이픈 (예: weekly-report). 한글이면 직접 영어로 바꿔서 넣는다.
    description: 무엇을 하고 '언제' 쓰는지 (사용자가 할 법한 말 포함). < > 금지, 1024자 이내.
    body: SKILL.md 본문 마크다운 (frontmatter 제외).
    references/scripts/assets: {파일이름: 내용} 딕셔너리.
    """
    slug = _slug(name)
    if not slug:
        raise ValueError("name 은 영어 소문자·숫자·하이픈으로 지어야 한다 (예: weekly-report)")
    d = SKILLS / slug
    if d.exists() and not overwrite:
        raise FileExistsError(f"이미 있는 스킬: {d} (고치려면 overwrite=True)")
    desc = " ".join(str(description).split()).replace("<", "(").replace(">", ")")
    d.mkdir(parents=True, exist_ok=True)
    (d / "SKILL.md").write_text(
        f"---\nname: {slug}\ndescription: {desc}\n---\n\n{body.strip()}\n", encoding="utf-8")
    for sub, files in (("references", references), ("scripts", scripts), ("assets", assets)):
        for fname, content in (files or {}).items():
            p = d / sub / Path(fname).name
            p.parent.mkdir(exist_ok=True)
            p.write_text(content, encoding="utf-8")
            if sub == "scripts":
                p.chmod(0o755)
    ok, msg = validate_skill(d)
    print(("✅ " if ok else "❌ ") + f"{slug}: {msg}")
    print(f"저장 위치: {d}")
    for p in sorted(d.rglob("*")):
        if p.is_file():
            print("  -", p.relative_to(d))
    if not ok:
        raise ValueError(msg)
    return str(d)


def validate(name_or_path):
    d = Path(name_or_path).expanduser()
    if not d.is_absolute():
        d = SKILLS / name_or_path
    ok, msg = validate_skill(d)
    print(("✅ " if ok else "❌ ") + msg)
    return ok


def package(name_or_path, out_dir=None):
    """검증 후 skill.zip 으로 묶는다 (기본 위치: ~/local-claude/workspace/<이름>/skill.zip)."""
    d = Path(name_or_path).expanduser()
    if not d.is_absolute():
        d = SKILLS / name_or_path
    ok, msg = validate_skill(d)
    if not ok:
        raise ValueError(f"검증 실패: {msg}")
    out = Path(out_dir).expanduser() if out_dir else OUT / d.name
    out.mkdir(parents=True, exist_ok=True)
    z = out / "skill.zip"
    with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED) as zf:
        for p in d.rglob("*"):
            if p.is_file() and "__pycache__" not in p.parts:
                zf.write(p, p.relative_to(d.parent))
    print(f"✅ {z} ({z.stat().st_size:,} bytes)")
    return str(z)


def list_skills():
    for p in sorted(SKILLS.glob("*/SKILL.md")):
        m = re.search(r"^description:\s*(.*)$", p.read_text(encoding="utf-8"), re.M)
        print(f"- {p.parent.name}: {(m.group(1) if m else '')[:80]}")


if __name__ == "__main__":
    list_skills()
