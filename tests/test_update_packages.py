"""更新 VCStage keeps the Python packages of the student (docs/adr/0011, VC-455): the commands of shell/update_vcstage.

uv is the real one. It has no network: it finds only the small packages that this file makes."""

import os
import shutil
import subprocess
import sys
import tomllib
import zipfile
from pathlib import Path

import pytest
from packaging.markers import Marker

from test_update_vcstage import (PROGRAM, SECRET, World, contents, git, make_small, only_the_git_settings_of,  # noqa: F401
                                 section, world, write)

FIRST = '''[project]
name = "vcstage"
version = "0.1.0"
requires-python = ">=3.10"
dependencies = [
    "web>=1.0",
    "old-one>=1.0",
]

[dependency-groups]
dev = [
    "checks>=1.0",
]
'''
SECOND = '''# The settings of VCStage
[project]
name = "vcstage"
version = "0.2.0"
requires-python = ">=3.10"
dependencies = [
    "web>=1.0",   # the pages
    "tools==1.0",
    "limits>=2"   # no comma here
]

[dependency-groups]
dev = ["checks>=1.0"]
'''
REPO = Path(__file__).resolve().parent.parent
TITLE = "留著你加的 Python 套件"


def make_packages(folder, *packages):
    folder.mkdir(exist_ok=True)
    for name, version, *needs in (package.split() for package in packages):
        with zipfile.ZipFile(folder / f"{name}-{version}-py3-none-any.whl", "w") as wheel:
            inside = f"{name}-{version}.dist-info/"
            wheel.writestr(inside + "METADATA", f"Metadata-Version: 2.1\nName: {name}\nVersion: {version}\n"
                           + "".join(f"Requires-Dist: {need}\n" for need in needs))
            wheel.writestr(inside + "WHEEL", "Wheel-Version: 1.0\nRoot-Is-Purelib: true\nTag: py3-none-any\n")
            wheel.writestr(inside + "RECORD", "")


def uv(folder, *words):
    done = subprocess.run(["uv", *words], cwd=folder, capture_output=True)
    assert done.returncode == 0, done.stderr.decode("utf-8", "replace")


def only_our_packages(place, patch):
    for name in [name for name in os.environ if name.startswith("UV_")]:
        patch.delenv(name)
    for name, value in {"UV_OFFLINE": "1", "UV_NO_CONFIG": "1", "UV_FIND_LINKS": str(place / "packages"),
                        "UV_CACHE_DIR": str(place / "cache"), "UV_PYTHON": sys._base_executable}.items():
        patch.setenv(name, value)


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    """The two publications also have pyproject.toml and uv.lock. The newer versions of the packages come later."""
    place = tmp_path_factory.mktemp("built")
    with pytest.MonkeyPatch.context() as patch:
        only_the_git_settings_of(place, patch)
        only_our_packages(place, patch)
        make_packages(place / "packages", "web 1.0", "old_one 1.0", "checks 1.0", "tools 1.0", "limits 2.0", "limits 3.0",
                      "graphs 1.0 web", "My_Maps 1.0", "opencc 1.4.2", "pypdf 7.4.2")
        made = World(place)
        made.build()
        for number, text in (("3", FIRST), ("4", SECOND)):
            write(made.template, {"pyproject.toml": text})
            uv(made.template, "lock")
            made.publish({"shell/a.py": f"a{number}\n"}, number)
            if number == "3":
                made.make_project()
        make_packages(place / "packages", "web 1.5", "graphs 2.0 web", "tools 2.0")
        make_small(made)
    return place


@pytest.fixture(autouse=True)
def packages(built, monkeypatch):
    only_our_packages(built, monkeypatch)


def add(world, *words):
    """As a student does it."""
    uv(world.project, "add", "--no-sync", *words)


def change(world, old, new):
    text = world.text("pyproject.toml")
    assert old in text
    write(world.project, {"pyproject.toml": text.replace(old, new)})


def versions(world, path="uv.lock"):
    lines = world.text(path).splitlines()
    return {line.split('"')[1]: lines[number + 1].split('"')[1] for number, line in enumerate(lines)
            if line.startswith("name = ")}


def published(world, path):
    return (world.template / path).read_text(encoding="utf-8")


# --- only added packages
def test_added_packages_go_into_the_new_file_without_a_question(world):
    add(world, "graphs==1.0", "my-maps")
    student = world.files()
    for command in ("check", "start"):
        said = world.ok(command)
        assert section(said, TITLE) == ["graphs==1.0", "my-maps>=1.0"]
        assert section(said, "換成新版") == ["pyproject.toml", "shell/a.py", "uv.lock"]
        assert "要合併" not in said and "要問學生" not in said
    said = world.ok("finish")
    assert section(said, TITLE) == ["graphs==1.0", "my-maps>=1.0"]
    assert "uv 依照你的套件重新產生了 uv.lock" in said
    assert world.text("pyproject.toml") == SECOND.replace('''    "limits>=2"   # no comma here
''', '''    "limits>=2",   # no comma here
    "graphs==1.0",
    "my-maps>=1.0",
''')
    # web stays at our version, although there is a newer one
    assert versions(world) == {"checks": "1.0", "graphs": "1.0", "limits": "3.0", "my-maps": "1.0", "tools": "1.0",
                               "vcstage": "0.2.0", "web": "1.0"}
    uv(world.project, "lock", "--check")
    assert git(world.project, "status", "--porcelain") == ""
    assert world.show("pyproject.toml", "HEAD~1") == student["pyproject.toml"].decode("utf-8").replace("\r\n", "\n")
    assert not (world.project / ".venv").exists()
    assert "已經是最新版" in world.ok("check")


def test_an_added_package_keeps_the_version_that_the_student_has(world):
    add(world, "graphs==1.0")
    change(world, "graphs==1.0", "graphs>=1.0")
    world.ok("start")
    world.ok("finish")
    assert versions(world)["graphs"] == "1.0"


def test_a_newer_version_comes_when_the_one_of_the_student_is_gone(world):
    add(world, "graphs==1.0")
    change(world, "graphs==1.0", "graphs>=1.1")   # uv.lock still says 1.0
    world.ok("start")
    world.ok("finish")
    assert versions(world)["graphs"] == "2.0"


def test_packages_in_other_lists_and_from_another_source(world):
    make_packages(world.project / "stage/我的", "mine 1.0")
    add(world, "--dev", "my-maps")
    add(world, "--group", "charts", "graphs==1.0; sys_platform == 'win32'")
    add(world, "--optional", "more", "graphs[all]==1.0")
    add(world, "./stage/我的/mine-1.0-py3-none-any.whl")
    said = world.ok("start")
    assert "pyproject.toml" in section(said, "換成新版")
    said = world.ok("finish")
    assert section(said, TITLE) == ["mine", "graphs[all]==1.0", "my-maps>=1.0", "graphs==1.0 ; sys_platform == 'win32'"]
    text = world.text("pyproject.toml")
    assert text.startswith(SECOND.split('    "limits')[0])
    assert 'dev = ["checks>=1.0", "my-maps>=1.0"]' in text
    assert '''charts = [
    "graphs==1.0 ; sys_platform == 'win32'",
]''' in text
    assert '''[project.optional-dependencies]
more = [
    "graphs[all]==1.0",
]''' in text
    assert '''[tool.uv.sources]
mine = { path = "stage/我的/mine-1.0-py3-none-any.whl" }''' in text
    assert versions(world)["mine"] == "1.0"


def test_packages_stay_when_the_new_version_did_not_change_the_file(world):
    """Also the lock of the student stays as it is. uv has nothing to do."""
    world.make_project()
    world.publish({"shell/a.py": "a5\n"}, "5")
    add(world, "graphs")
    before = world.files()
    assert section(world.ok("check"), TITLE) == ["graphs>=2.0"]
    world.ok("start")
    said = world.ok("finish")
    assert section(said, TITLE) == ["graphs>=2.0"] and "只有你改過" not in said and "uv 依照" not in said
    for path in ("pyproject.toml", "uv.lock"):
        assert world.files()[path] == before[path]


def test_a_new_lock_of_ours_also_comes_when_only_the_lock_is_new(world):
    world.make_project()
    uv(world.template, "lock", "--upgrade-package", "web")
    world.publish({}, "5")
    add(world, "graphs==1.0")
    assert versions(world)["web"] == "1.0"
    world.ok("start")
    world.ok("finish")
    assert versions(world)["web"] == "1.5" and versions(world)["graphs"] == "1.0"


# --- the same package on both sides
@pytest.mark.parametrize("mine, result", [
    ("Tools==1.0", "tools==1.0"), ("tools", "tools==1.0"), ("tools>=0.5,!=0.7", "tools==1.0,>=0.5,!=0.7"),
    ("tools[all]~=1.0", "tools[all]==1.0,~=1.0"), ("tools==1.*", "tools==1.0,==1.*")])
def test_a_package_that_both_sides_added_is_there_one_time(world, mine, result):
    change(world, '    "web>=1.0",\n', f'    "web>=1.0",\n    "{mine}",\n')
    world.ok("start")
    said = world.ok("finish")
    assert section(said, TITLE) == [result]
    assert world.text("pyproject.toml") == SECOND.replace("tools==1.0", result)


@pytest.mark.parametrize("mine", ["tools==2.0", "tools>1.0", "tools<1", "tools~=1.1", "tools!=1.0", "tools>=1.0.post1",
                                  "tools==1.0rc1", "tools @ https://example.com/tools-1.0-py3-none-any.whl"])
def test_two_limits_that_cannot_both_be_true_are_a_question(world, mine):
    change(world, '    "web>=1.0",\n', f'    "web>=1.0",\n    "{mine}",\n    "graphs",\n')
    said = world.ok("check")
    assert section(said, "要問學生") == [
        f"pyproject.toml（套件 tools：新版要 tools==1.0，你的是 {mine}。其他內容都用新版，也留著你的其他套件）"]
    assert section(said, TITLE) == ["graphs"]
    assert "uv.lock" not in "".join(section(said, "要問學生") + section(said, "要合併"))


@pytest.mark.parametrize("ours, mine, is_question", [
    ("<2", ">=2.0rc1", True), ("<2", "==2.0.dev1", True), ("<2.0.post1", ">2.0", True), ("<2.0.post1", ">=2.0", False),
    ("<2.0rc2", "==2.0rc1", False), ("<2", ">1.0", False), ("<2.1", ">=2.0rc1", False), ("<=2", ">=2.0rc1", False),
    (">1.0", "==1.0.post1", True), (">1.0", ">=1.0.post1", False), (">1.0.post1", "==1.0.post2", False),
    (">1.0", "==1.0+cpu", True), (">1.0", "==1.0.1", False)])
def test_limits_without_the_early_and_the_late_versions_of_the_limit(world, ours, mine, is_question):
    """PEP 440: <2 does not take 2.0rc1, and >1.0 does not take 1.0.post1."""
    write(world.template, {"pyproject.toml": SECOND.replace("tools==1.0", "tools" + ours)})
    world.publish({}, "5")
    change(world, '    "web>=1.0",\n', f'    "web>=1.0",\n    "tools{mine}",\n')
    assert bool(section(world.ok("check"), "要問學生")) == is_question


@pytest.mark.parametrize("answer, limit, version", [("new", "tools==1.0", "1.0"), ("mine", "tools==2.0", "2.0")])
def test_the_student_chooses_the_limit_and_gets_all_the_rest(world, answer, limit, version):
    add(world, "tools==2.0", "graphs==1.0")
    before = world.files()
    world.ok("start")
    assert world.files()["pyproject.toml"] == before["pyproject.toml"]
    world.stops("choose", "不能合併", "combined", "pyproject.toml")
    world.ok("choose", "new" if answer == "mine" else "mine", "pyproject.toml")
    world.ok("choose", answer, "pyproject.toml")
    said = world.ok("finish")
    assert section(said, TITLE) == [limit, "graphs==1.0"]
    text = world.text("pyproject.toml")
    assert text == SECOND.replace("tools==1.0", limit).replace('''"limits>=2"   # no comma here
''', '''"limits>=2",   # no comma here
    "graphs==1.0",
''')
    assert versions(world)["tools"] == version
    assert git(world.project, "status", "--porcelain") == ""


def test_the_limits_count_also_in_another_list(world):
    """uv installs one version for all lists."""
    add(world, "--group", "charts", "tools==2.0")
    assert "tools==2.0" in section(world.ok("start"), "要問學生")[0]
    world.ok("choose", "new", "pyproject.toml")
    world.ok("finish")
    assert 'charts = [\n    "tools==1.0",\n]' in world.text("pyproject.toml")


def test_a_choice_goes_back_with_cancel(world):
    add(world, "tools==2.0")
    before = world.files()
    world.ok("start")
    world.ok("choose", "mine", "pyproject.toml")
    world.ok("cancel")
    assert world.files() == before


# --- more than added packages
@pytest.mark.parametrize("old, new", [
    ('    "old-one>=1.0",\n', ""), ("web>=1.0", "web==1.0"), ('version = "0.1.0"', 'version = "9"'),
    ("[dependency-groups]", "[tool.uv]\ndefault-groups = []\n\n[dependency-groups]"),
    ('"web>=1.0",', '"web>=1.0",  # my words'), ('    "checks>=1.0",\n', '    { include-group = "charts" },\n'),
    ("[dependency-groups]", '[tool.uv.sources]\nweb = { path = "web" }\n\n[dependency-groups]')])
def test_another_change_follows_the_rule_for_both_sides(world, old, new):
    change(world, old, new)
    change(world, "dependencies = [\n", 'dependencies = [\n    "graphs",\n')
    said = world.ok("start")
    assert section(said, "要合併") == ["pyproject.toml（新版那一份已經加上你的套件）"]
    assert "要問學生（" not in said
    folder = contents(said)["新版"]
    assert '"graphs"' in (folder / "pyproject.toml").read_text(encoding="utf-8")


def test_a_combined_file_gets_a_lock_and_says_which_packages_stay_and_which_are_gone(world):
    add(world, "graphs==1.0", "my-maps")
    change(world, '    "old-one>=1.0",\n', "")
    world.ok("start")
    write(world.project, {"pyproject.toml": SECOND + "[broken\n"})
    assert "TOML" in world.stops("choose", "還沒有合併好", "combined", "pyproject.toml")
    write(world.project, {"pyproject.toml": SECOND.replace('"web>=1.0",', '"web>=1.0", "graphs==1.0",')})
    world.ok("choose", "combined", "pyproject.toml")
    said = world.ok("finish")
    assert section(said, "合併了") == ["pyproject.toml"]
    assert section(said, TITLE) == ["graphs==1.0"]
    assert section(said, "你加過，但是更新後沒有") == ["my-maps"]
    assert versions(world)["graphs"] == "1.0" and "my-maps" not in versions(world)


def test_the_new_version_of_a_combined_file_still_has_the_packages(world):
    add(world, "graphs==1.0")
    change(world, 'version = "0.1.0"', 'version = "9"')
    world.ok("start")
    world.ok("choose", "new", "pyproject.toml")
    assert section(world.ok("finish"), TITLE) == ["graphs==1.0"]
    assert 'version = "0.2.0"' in world.text("pyproject.toml") and versions(world)["graphs"] == "1.0"


def test_the_student_keeps_the_own_file_and_gets_a_lock_for_it(world):
    change(world, 'version = "0.1.0"', 'version = "9"')
    before = world.text("pyproject.toml")
    world.ok("start")
    world.ok("choose", "mine", "pyproject.toml")
    world.ok("finish")
    assert world.text("pyproject.toml") == before
    assert versions(world)["vcstage"] == "9"
    uv(world.project, "lock", "--check")


def test_a_file_that_nobody_can_read_is_combined(world):
    write(world.project, {"pyproject.toml": "[project\n"})
    assert section(world.ok("check"), "要合併") == ["pyproject.toml"]


# --- uv.lock
def without_uv():
    """Only git and the system. Then a call of uv stops the update."""
    folders = {str(Path(shutil.which("git")).parent), os.environ.get("SYSTEMROOT", "/bin") + "/System32"}
    assert not shutil.which("uv", path=os.pathsep.join(folders))
    return {**os.environ, "PATH": os.pathsep.join(folders)}


@pytest.mark.parametrize("description", ["", 'description = "mine"\n'])
def test_without_added_packages_our_lock_comes_as_it_is_and_uv_does_not_run(world, description):
    """Another uv.lock of the student is no question."""
    write(world.project, {"uv.lock": world.text("uv.lock") + "# mine\n"})
    if description:
        change(world, "[project]\n", "[project]\n" + description)
    said = world.ok("start")
    assert "uv.lock" in section(said, "換成新版")
    if description:
        write(world.project, {"pyproject.toml": SECOND.replace("[project]\n", "[project]\n" + description)})
        world.ok("choose", "combined", "pyproject.toml")
    done = world.run("finish", env=without_uv())
    assert done.returncode == 0, done.stderr.decode("utf-8")
    assert world.text("uv.lock") == published(world, "uv.lock")
    assert "mine" in world.show("uv.lock", "HEAD~1")


@pytest.mark.parametrize("why", ["no network", "no uv"])
def test_when_uv_cannot_make_the_lock_all_files_go_back(world, why):
    add(world, "graphs==1.0")
    if why == "no network":
        change(world, "graphs==1.0", "far-away>=1.0")
    write(world.project, {".env": SECRET, ".venv/mine.txt": "x\n", "stage/index.html": "my page\n"})
    before = world.files()
    world.ok("start")
    done = world.run("finish", env=without_uv() if why == "no uv" else None)
    said = done.stderr.decode("utf-8")
    assert done.returncode == 1 and "已經全部退回" in said and "請" in said and "Traceback" not in said
    assert ("找不到 uv" if why == "no uv" else "far-away") in said and "secret" not in said
    assert world.files() == before
    assert git(world.project, "status", "--porcelain") == ""
    assert len(world.log()) == 2
    world.stops("finish", "還沒有開始更新")


def test_when_the_app_does_not_open_the_new_lock_also_goes_back(world):
    add(world, "graphs==1.0")
    before = world.files()
    world.ok("start")
    world.app_fails()
    assert "已經全部退回" in world.run("finish").stderr.decode("utf-8")
    assert world.files() == before


def test_the_settings_of_another_uv_project_do_not_reach_uv(world, monkeypatch):
    add(world, "graphs==1.0")
    monkeypatch.setenv("UV_FROZEN", "1")
    monkeypatch.setenv("UV_PROJECT", str(world.template))
    world.ok("start")
    world.ok("finish")
    assert versions(world)["graphs"] == "1.0"


OTHER = {"UV_PROJECT": "elsewhere", "UV_WORKING_DIR": "elsewhere", "UV_WORKING_DIRECTORY": "elsewhere", "UV_FROZEN": "1",
         "UV_LOCKED": "1", "UV_NO_SYNC": "1", "UV_NO_PROJECT": "1", "UV_ENV_FILE": "elsewhere/.env",
         "UV_PROJECT_ENVIRONMENT": "elsewhere/.venv", "VIRTUAL_ENV": "elsewhere/.venv"}


@pytest.mark.parametrize("way", ["import app_opens", "import shell.update_vcstage.app_opens as app_opens"])
def test_the_check_opens_the_project_that_it_gets_and_not_another_one(tmp_path, way):
    """The update program and publish/template.py import app_opens in two ways."""
    app = "import http.server, sys\n\ndef main():\n    http.server.HTTPServer(('127.0.0.1', int(sys.argv[-1])), Page)"
    page = ("class Page(http.server.BaseHTTPRequestHandler):\n    def do_GET(self):\n"
            "        self.send_response(200)\n        self.end_headers()\n")
    settings = ('[project]\nname = "tried"\nversion = "1"\nrequires-python = ">=3.10"\n[project.scripts]\napp = "tried:main"\n'
                '[build-system]\nrequires = ["uv_build"]\nbuild-backend = "uv_build"\n[tool.uv.build-backend]\nmodule-root = ""\n')
    write(tmp_path, {"good/pyproject.toml": settings, "good/tried/__init__.py": f"{app}.serve_forever()\n\n{page}",
                     "elsewhere/pyproject.toml": settings, "elsewhere/tried/__init__.py": "def main():\n    raise SystemExit('elsewhere')\n"})
    code = (f"import sys; sys.path[:0] = {[str(PROGRAM), str(PROGRAM.parents[1])]!r}; {way}; from pathlib import Path;"
            "print(app_opens.why_it_does_not_open(Path('good')))")
    done = subprocess.run([sys._base_executable, "-I", "-c", code], cwd=tmp_path, env={**os.environ, **OTHER}, capture_output=True)
    assert done.stdout.decode("utf-8", "replace").strip() == "None", done.stderr.decode("utf-8", "replace")


# --- opencc (VC-600), which not every computer can install
def opencc_line():
    settings = tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))
    line, = [line for line in settings["project"]["dependencies"] if line.startswith("opencc")]
    return line


@pytest.mark.parametrize("system, machine, python, is_needed", [
    ("win32", "AMD64", "3.10", True), ("win32", "AMD64", "3.14", True), ("win32", "ARM64", "3.12", False),
    ("win32", "AMD64", "3.15", False), ("win32", "ARM64", "3.15", False), ("win32", "AMD64", "3.16", False),
    ("darwin", "arm64", "3.14", True), ("darwin", "arm64", "3.15", False), ("linux", "x86_64", "3.14", True),
    ("linux", "x86_64", "3.15", False)])
def test_our_lock_asks_for_opencc_only_where_it_can_be_installed(system, machine, python, is_needed):
    """opencc 1.4.2 has no wheel for Windows ARM, and none for Python 3.15 or later."""
    packages = tomllib.loads((REPO / "uv.lock").read_text(encoding="utf-8"))["package"]
    asking = [(package["name"], need) for package in packages for need in package.get("dependencies", [])
              if need["name"] == "opencc"]
    assert [name for name, _ in asking] == ["vcstage"]
    computer = {"sys_platform": system, "platform_machine": machine, "python_version": python,
                "python_full_version": f"{python}.0"}
    assert Marker(asking[0][1]["marker"]).evaluate(computer) == is_needed


# --- pypdf (VC-676), which reads the PDF files of the 參考資料
@pytest.mark.parametrize("own_package", [False, True])
def test_an_update_brings_pypdf_into_an_old_project_and_peas_stays_installed(world, own_package):
    settings = tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))
    line, = [line for line in settings["project"]["dependencies"] if line.startswith("pypdf")]
    write(world.template, {"pyproject.toml": SECOND.replace('    "web>=1.0",', f'''    "web>=1.0",
    "{line}",''')})
    uv(world.template, "lock")
    world.publish({}, "5")
    if own_package:
        add(world, "graphs==1.0")
    assert "pypdf" not in versions(world)
    world.ok("start")
    world.ok("finish")
    assert versions(world)["pypdf"] == line.partition("==")[2] and ("graphs" in versions(world)) == own_package
    # a change of this list means that each student installs PEAS again
    assert "pypdf" not in (REPO / "shell/peas/packages.txt").read_text(encoding="utf-8").lower()


@pytest.mark.parametrize("own_package", [False, True])
def test_an_update_brings_opencc_into_an_old_project(world, own_package):
    write(world.template, {"pyproject.toml": SECOND.replace('    "web>=1.0",', f'''    "web>=1.0",
    "{opencc_line()}",''')})
    uv(world.template, "lock")
    world.publish({}, "5")
    if own_package:
        add(world, "graphs==1.0")
    assert "opencc" not in versions(world)
    world.ok("start")
    world.ok("finish")
    assert f'"{opencc_line()}"' in world.text("pyproject.toml")
    assert versions(world)["opencc"] == "1.4.2" and ("graphs" in versions(world)) == own_package
    uv(world.project, "lock", "--check")


# --- the Python that runs the program
def test_an_old_python_stops_with_one_sentence(world):
    before = world.state()
    old = ("import runpy, sys; sys.version_info = (3, 10, 9); sys.argv = sys.argv[1:];"
           "runpy.run_path(sys.argv[0], run_name='__main__')")
    done = subprocess.run([sys._base_executable, "-I", "-c", old, str(PROGRAM), "start", str(world.project)],
                          capture_output=True)
    said = done.stderr.decode("utf-8")
    assert done.returncode == 1 and "3.10" in said and "3.11" in said and "請" in said and len(said.splitlines()) == 1
    assert world.state() == before
