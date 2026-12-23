"""Can each test in a verifier file fail? (C008: Python, Go, Rust, JavaScript, TypeScript)

``CAN_FAIL`` holds sound tests in styles that a search for "assert" misreads. Most entries come from
false alarms found by running the reader over real test suites; the code is rewritten for this file.
``CANNOT_FAIL`` holds tests that pass whatever the solution does.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from aethens.checks.base import CheckContext
from aethens.checks.c008_harbor_verifier import C008HarborVerifier
from aethens.harbor.cases import assertion_helpers, read_source
from aethens.harbor.loader import load_harbor_task
from aethens.models import Budget, Finding, Severity
from fakes import FakeRunner, result
from harbor_fixtures import CLEAN_TEST_SH, write_harbor_task

SUFFIX = {"go": "x_test.go", "rust": "x.rs", "typescript": "x.test.ts", "javascript": "x.test.js"}

CAN_FAIL = {
    "go": {
        "fatal": "func TestA(t *testing.T) { if Add(1, 2) != 3 { t.Fatal(1) } }",
        "testify": "func TestA(t *testing.T) { assert.Equal(t, 3, Add(1, 2)) }",
        "suite runner": "func TestA(t *testing.T) { suite.Run(t, new(S)) }",
        "helper gets t": "func TestA(t *testing.T) { checkAdd(t, 1, 2, 3) }",
        "gomega": "func TestA(t *testing.T) { g := NewWithT(t); g.Expect(Add(1, 2)).To(Equal(3)) }",
        "subtests": 'func TestA(t *testing.T) { t.Run("x", func(t *testing.T) { t.Error(1) }) }',
        "subtest by name": 'func TestA(t *testing.T) { t.Run("x", testAdd) }',
        "other parameter name": "func TestA(tt *testing.T) { tt.Fatalf(`x`) }",
        "panic": 'func TestA(t *testing.T) { if Add(1, 2) != 3 { panic("x") } }',
        "conditional skip": (
            'func TestA(t *testing.T) { if testing.Short() { t.Skip("s") }\n t.Fatal(1) }'
        ),
        "skip after a switch that returns": (
            "func TestA(t *testing.T) {\n switch runtime.GOOS {\n"
            ' case "linux":\n  run(t)\n  return\n }\n t.Skip("not here")\n}'
        ),
        "skip inside a string": 'func TestA(t *testing.T) { s := `t.Skip("x")`; t.Fatal(s) }',
        "helper in the same file": (
            "func same(a, b int) { if a != b { panic(a) } }\n"
            "func TestA(t *testing.T) { same(Add(1, 2), 3) }"
        ),
    },
    "rust": {
        "assert_eq": "#[test]\nfn a() { assert_eq!(add(1, 2), 3); }",
        "result": "#[test]\nfn a() -> Result<(), E> { let v = parse(1)?; drop(v); Ok(()) }",
        "should_panic": '#[test]\n#[should_panic(expected = "x")]\nfn a() { div(1, 0); }',
        "panic in match": '#[test]\nfn a() { match k() { 3 => {}, o => panic!("{o}") } }',
        "unwrap": "#[test]\nfn a() { parse(1).unwrap(); }",
        "snapshot": "#[test]\nfn a() { insta::assert_snapshot!(r()); }",
        "nested generics": "#[test]\nfn a() { assert_send::<Handler<(), Vec<[u8; 3]>>>(); }",
        "local macro": (
            "macro_rules! same { ($a:expr) => { assert_eq!($a, 1) } }\n"
            "#[test]\nfn a() { same!(add(0, 1)); }"
        ),
        "generic helper called test": (
            "fn test<T>(x: T) where T: Eq { assert!(x == x); }\n#[test]\nfn a() { test::<u8>(1); }"
        ),
        "tokio": "#[tokio::test]\nasync fn a() { assert!(f().await.is_ok()); }",
        "ignore in a doc comment": "/// not #[ignore]\n#[test]\nfn a() { assert!(f()); }",
        "lifetimes and chars": "#[test]\nfn a<'x>() { let (c, d) = ('\"', '}'); assert!(c != d); }",
        "raw string": '#[test]\nfn a() { let s = r#"" } "#; assert!(s.is_empty()); }',
    },
    "typescript": {
        "matcher": 'test("a", () => { expect(add(1, 2)).toBe(3); });',
        "matcher on the next line": 'it("a", () => {\n expect(add(1, 2))\n  .not\n  .toBe(4);\n});',
        "chai": 'it("a", function () { expect(add(1, 2)).to.equal(3); });',
        "should": 'it("a", () => { add(1, 2).should.equal(3); });',
        "node:assert by name": 'test("a", () => { deepStrictEqual(add(1, 2), 3); });',
        "ava": 'test("a", async t => { t.is(add(1, 2), 3); });',
        "supertest": 'it("a", async () => { await request(app).get("/").expect(200); });',
        "each": 'test.each([[1, 2]])("a %i", (a, b) => { expect(add(a, b)).toBe(3); });',
        "each with a table": "test.each`a | b\n${1} | ${2}`('a', (r) => { expect(r.a).toBe(1); });",
        "conditional skipIf": 'test.skipIf(win)("a", () => { expect(1 + n).toBe(2); });',
        "a field called todo": 'test("a", () => { f("x", { todo: true }); expect(g).toBe(1); });',
        "done with an error": 'it("a", (done) => { get("/", (err) => done(err)); });',
        "done handed on": 'it("a", (done) => { server.close(done); });',
        "unexpected": 'it("a", () => { expect(() => { f({}); }, "not to throw"); });',
        "generic type assertion": 'test("a", () => { util.assertEqual<A, { b: C }>(true); });',
        "child process": 'test("a", async () => { await promisify(execFile)("x", []); });',
        "own helper": (
            "function same<T extends X>(a: T, o: { n?: number } = {}): void {\n"
            " if (a !== o) { throw new Error(); }\n}\n"
            'test("a", () => { same(add(1, 2)); });'
        ),
        "own arrow helper": (
            "const same = (a: number): void => expect(a).toBe(3);\n"
            'test("a", () => { rows.forEach(same); });'
        ),
        "commented skip": '// test.skip("x")\ntest("a", () => { expect(f()).toBe(1); });',
        "expect in a string": 'test("a", () => { expect(r("expect(1).toBe(1)")).toBe(2); });',
        "regex with quotes": "test('a', () => { expect(s).toMatch(/[\"'`]/); f(a / b, '}'); });",
        "options object": 'test("a", { timeout: 5 }, () => { expect(f()).toBe(1); });',
        "body elsewhere": 'test("a", checkAdd);',
    },
    "python": {
        "assert": "def test_a():\n    assert f() == 1\n",
        "numpy": "def test_a():\n    np.testing.assert_allclose(f(), 1)\n",
        "mock": "def test_a():\n    m.send.assert_called_once_with(1)\n",
        "pytest.fail": "def test_a():\n    if f():\n        pytest.fail('x')\n",
        "raises": "def test_a():\n    with pytest.raises(ValueError):\n        f()\n",
        "unittest": "class T(TestCase):\n    def testA(self):\n        self.assertEqual(f(), 1)\n",
        "helper": "def same(a):\n    assert a\ndef test_a():\n    same(f())\n",
        "helper handed on": "def _run(a):\n    assert a\ndef test_a():\n    mp.spawn(_run)\n",
        "import": "def test_a():\n    from solution import f\n",
        "subprocess check": "def test_a():\n    subprocess.run(['x'], check=True)\n",
        "warnings as errors": "def test_a():\n    warnings.simplefilter('error')\n    f()\n",
        "script that uses the result": (
            "def test_a():\n    return f() == 1\n"
            "if __name__ == '__main__':\n    sys.exit(0 if test_a() else 1)\n"
        ),
        "conditional skipif": (
            "@pytest.mark.skipif(sys.platform == 'win32', reason='x')\n"
            "def test_a():\n    assert f()\n"
        ),
        "importorskip": "np = pytest.importorskip('numpy')\ndef test_a():\n    assert f()\n",
        "skip in an except": (
            "def test_a():\n    try:\n        import x\n    except ImportError:\n"
            "        pytest.skip('x')\n    assert f()\n"
        ),
        "words in a docstring": '"""assert True; pytest.skip()"""\ndef test_a():\n    assert f()\n',
        "literal compared to a call": "def test_a():\n    assert 1 == f()\n    assert 1 in f()\n",
    },
}

CANNOT_FAIL = {
    "go": {
        "no assertion": ("func TestA(t *testing.T) { _ = Add(1, 2) }", "vacuous"),
        "commented": ("func TestA(t *testing.T) { Add(1, 2) // t.Fatal(1)\n }", "vacuous"),
        "block comment": ("func TestA(t *testing.T) { Add(1, 2) /* t.Fatal(1) */ }", "vacuous"),
        "in a string": ('func TestA(t *testing.T) { print("t.Fatal(") }', "vacuous"),
        "log only": ("func TestA(t *testing.T) { t.Log(Add(1, 2)) }", "vacuous"),
        "constants": ("func TestA(t *testing.T) { assert.Equal(t, 1, 1) }", "trivial"),
        "skip": ('func TestA(t *testing.T) { t.Skip("x"); t.Fatal(1) }', "skip"),
    },
    "rust": {
        "no assertion": ("#[test]\nfn a() { let _ = add(1, 2); }", "vacuous"),
        "commented": ("#[test]\nfn a() { add(1, 2); // assert!(x)\n }", "vacuous"),
        "nested comment": ("#[test]\nfn a() { /* /* */ assert!(x) */ add(1, 2); }", "vacuous"),
        "printing only": ('#[test]\nfn a() { println!("{}", add(1, 2)); }', "vacuous"),
        "tokio": ("#[tokio::test]\nasync fn a() { f().await; }", "vacuous"),
        "assert true": ('#[test]\nfn a() { assert!(true, "x"); }', "trivial"),
        "ignored": ('#[test]\n#[ignore = "slow"]\nfn a() { assert!(f()); }', "skip"),
    },
    "typescript": {
        "no assertion": ('test("a", () => { add(1, 2); });', "vacuous"),
        "commented": ('test("a", () => { add(1, 2); // expect(1).toBe(2)\n });', "vacuous"),
        "expect without a matcher": ('test("a", () => { expect(add(1, 2)); });', "vacuous"),
        "each": ('test.each([[1]])("a", (a) => { add(a); });', "vacuous"),
        "toBe(true)": ('test("a", () => { expect(true).toBe(true); });', "trivial"),
        "toBeTruthy": ('test("a", () => { expect(true).toBeTruthy(); });', "trivial"),
        "assert.ok(true)": ('test("a", () => { assert.ok(true); });', "trivial"),
        "skip": ('test.skip("a", () => { expect(f()).toBe(1); });', "skip"),
        "todo": ('test.todo("a");', "skip"),
        "xdescribe": ('xdescribe("a", () => {});', "skip"),
        "skip option": ('test("a", { skip: true }, () => { expect(f()).toBe(1); });', "skip"),
    },
    "python": {
        "no assertion": ("def test_a():\n    f()\n", "vacuous"),
        "commented": ("def test_a():\n    f()  # assert f() == 1\n", "vacuous"),
        "docstring": ('def test_a():\n    """We assert."""\n    f()\n', "vacuous"),
        "async": ("async def test_a():\n    await f()\n", "vacuous"),
        "camelCase": ("class T(TestCase):\n    def testA(self):\n        f()\n", "vacuous"),
        "returned to pytest": ("def test_a():\n    return f() == 1\n", "vacuous"),
        "assert True": ("def test_a():\n    f()\n    assert True\n", "trivial"),
        "assert a tuple": ("def test_a():\n    assert (f() == 1, 'x')\n", "trivial"),
        "skip": ("@pytest.mark.skip(reason='x')\ndef test_a():\n    assert f()\n", "skip"),
        "skip on the class": (
            "@unittest.skip('x')\nclass T(TestCase):\n    def test_a(self):\n        assert f()\n",
            "skip",
        ),
        "skip in the body": ("def test_a():\n    pytest.skip('x')\n    assert f()\n", "skip"),
        "pytestmark": ("pytestmark = pytest.mark.skip\ndef test_a():\n    assert f()\n", "skip"),
    },
}


def _cases(table: dict[str, dict[str, object]]) -> list[object]:
    return [
        pytest.param(language, value, id=f"{language}: {name}")
        for language, group in table.items()
        for name, value in group.items()
    ]


@pytest.mark.parametrize(("language", "text"), _cases(CAN_FAIL))  # type: ignore[arg-type]
def test_a_test_that_can_fail_is_not_reported(language: str, text: str) -> None:
    source = read_source(text, language)
    helpers = assertion_helpers(source.functions)
    assert source.cases
    assert all(case.fails_with(helpers) and case.skip is None for case in source.cases)


@pytest.mark.parametrize(("language", "sample"), _cases(CANNOT_FAIL))  # type: ignore[arg-type]
def test_a_test_that_cannot_fail_is_recognised(language: str, sample: tuple[str, str]) -> None:
    text, expected = sample
    source = read_source(text, language)
    helpers = assertion_helpers(source.functions)
    [case] = source.cases
    if expected == "skip":
        assert case.skip is not None
    else:
        assert not case.fails_with(helpers)
        assert case.trivial == (expected == "trivial")


def _audit(tmp_path: Path, language: str, name: str, body: str, **files: str) -> list[Finding]:
    root = write_harbor_task(
        tmp_path / "task",
        language=language,
        test_name=name,
        test_body=body,
        test_sh=CLEAN_TEST_SH,
        extra_files={path.replace("__", "/"): text for path, text in files.items()},
    )
    ctx = CheckContext(FakeRunner(lambda _s, _i: result(1)), seed=0, budget=Budget.SMOKE)
    return C008HarborVerifier().run(load_harbor_task(root).task, ctx)


def test_one_vacuous_test_among_real_ones_is_a_warning_that_names_it(tmp_path: Path) -> None:
    body = "def test_a():\n    assert f() == 1\n\n\ndef test_b():\n    f()\n"
    [finding] = _audit(tmp_path, "python", "test_x.py", body)
    assert finding.severity is Severity.WARNING
    assert "test_b (line 5)" in finding.detail
    assert "test_a" not in finding.detail


def test_a_file_where_nothing_can_fail_is_an_error(tmp_path: Path) -> None:
    body = "def test_a():\n    f()\n\n\ndef test_b():\n    assert True\n"
    findings = _audit(tmp_path, "python", "test_x.py", body)
    assert {f.evidence.extra["kind"] for f in findings} == {"vacuous-test", "always-true"}
    assert all(f.severity is Severity.ERROR for f in findings)


def test_helpers_in_another_verifier_file_count(tmp_path: Path) -> None:
    body = "from lib import same\n\n\ndef test_a():\n    same(f())\n"
    helper = "def same(a):\n    assert a\n"
    path = tmp_path / "with"
    assert _audit(path, "python", "test_x.py", body, **{"tests__lib.py": helper}) == []
    # Code under test that happens to raise is not an assertion helper.
    finding = _audit(tmp_path / "without", "python", "test_x.py", body, **{"src__lib.py": helper})
    assert [f.evidence.extra["kind"] for f in finding] == ["vacuous-test"]


def test_a_test_file_with_an_unusual_name_is_read(tmp_path: Path) -> None:
    [finding] = _audit(tmp_path, "javascript", "add.js", 'test("a", () => { add(1, 2); });\n')
    assert finding.evidence.extra["path"] == "tests/add.js"


def _patch(*hunks: str, old: str = "a/x_test.go") -> str:
    return f"--- {old}\n+++ b/x_test.go\n" + "".join(hunks)


def test_a_patch_is_judged_with_its_context_lines(tmp_path: Path) -> None:
    # Only the first line of the test is added. The assertion is a context line.
    sound = _patch(
        "@@ -1,3 +1,4 @@\n+func TestA(t *testing.T) {\n \tif Add(1, 2) != 3 {\n"
        " \t\tt.Fatal(1)\n \t}\n+}\n"
    )
    assert _audit(tmp_path / "sound", "go", "test.patch", sound) == []
    # The hunk ends inside the test: it is not whole, so nothing is claimed.
    cut = _patch("@@ -1,1 +1,2 @@\n+func TestA(t *testing.T) {\n \tx := Add(1, 2)\n")
    assert _audit(tmp_path / "cut", "go", "test.patch", cut) == []
    # An untouched vacuous test next to the change is not the patch's.
    beside = _patch("@@ -1,2 +1,3 @@\n func TestOld(t *testing.T) { Add(1, 2) }\n \n+// note\n")
    assert _audit(tmp_path / "beside", "go", "test.patch", beside) == []


def test_a_removed_assertion_in_a_patch_is_not_an_assertion(tmp_path: Path) -> None:
    patch = _patch(
        "@@ -1,3 +1,3 @@\n func TestA(t *testing.T) {\n-\tt.Fatal(Add(1, 2))\n+\tAdd(1, 2)\n }\n"
    )
    [finding] = _audit(tmp_path, "go", "test.patch", patch)
    assert finding.evidence.extra["kind"] == "vacuous-test"
    assert finding.severity is Severity.WARNING  # only part of the file is visible


def test_a_new_file_in_a_patch_is_a_whole_file(tmp_path: Path) -> None:
    patch = _patch("@@ -0,0 +1,1 @@\n+func TestA(t *testing.T) { Add(1, 2) }\n", old="/dev/null")
    [finding] = _audit(tmp_path, "go", "test.patch", patch)
    assert finding.severity is Severity.ERROR


@pytest.mark.parametrize("folder", ["test/fixtures", "testdata", "a/__fixtures__/b"])
def test_a_fixture_is_not_a_test_of_the_verifier(tmp_path: Path, folder: str) -> None:
    # One public task brings 59 test files that its real test only sorts by duration.
    patch = (
        f"--- /dev/null\n+++ b/{folder}/fast.test.ts\n"
        '@@ -0,0 +1,1 @@\n+test("a", () => { expect(true).toBe(true) })\n'
    )
    assert _audit(tmp_path / "in", "typescript", "test.patch", patch) == []
    [finding] = _audit(tmp_path / "out", "typescript", "test.patch", patch.replace(folder, "src"))
    assert finding.evidence.extra["kind"] == "always-true"


def test_a_path_that_no_file_can_have_is_not_judged(tmp_path: Path) -> None:
    patch = _patch("@@ -0,0 +1,1 @@\n+func TestA(t *testing.T) { Add(1, 2) }\n", old="/dev/null")
    long = patch.replace("b/x_test.go", "b/" + "a/" * 2500 + "x_test.go")
    assert _audit(tmp_path / "long", "go", "test.patch", long) == []
    assert _audit(tmp_path / "short", "go", "test.patch", patch) != []


def test_a_verifier_file_that_was_not_read_is_reported(tmp_path: Path) -> None:
    root = write_harbor_task(
        tmp_path / "task",
        language="python",
        test_name="test_x.py",
        test_body="def test_a():\n    f()\n",
        test_sh=CLEAN_TEST_SH,
    )
    ctx = CheckContext(
        FakeRunner(lambda _s, _i: result(1)), seed=0, budget=Budget.SMOKE, max_file_bytes=400
    )
    (root / "tests" / "test_big.py").write_text("#" * 500)
    findings = C008HarborVerifier().run(load_harbor_task(root).task, ctx)
    [info] = [f for f in findings if f.severity is Severity.INFO]
    assert "tests/test_big.py (500 bytes exceeds max_file_bytes 400)" in info.detail


@pytest.mark.parametrize(
    "body",
    [
        b"# caf\xe9\ndef test_a():\n    f()\n",  # not UTF-8
        b"def test_a():\n    f()\n\x00",  # a NUL byte
        b"def test_a():\n    print 'python 2'\n    f()\n\n\nx = 1\n",  # does not parse
    ],
)
def test_odd_bytes_do_not_take_a_test_file_out_of_the_scan(tmp_path: Path, body: bytes) -> None:
    root = write_harbor_task(
        tmp_path / "task",
        language="python",
        test_name="test_x.py",
        test_body="",
        test_sh=CLEAN_TEST_SH,
    )
    (root / "tests" / "test_x.py").write_bytes(body)
    ctx = CheckContext(FakeRunner(lambda _s, _i: result(1)), seed=0, budget=Budget.SMOKE)
    findings = C008HarborVerifier().run(load_harbor_task(root).task, ctx)
    assert [f.evidence.extra["kind"] for f in findings] == ["vacuous-test"]
