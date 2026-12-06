from jobpulse_ml.classify import CATEGORIES, classify, macro_f1
from jobpulse_ml.skills import extract_skills


def test_categories_cover_spec():
    for c in ["backend", "frontend", "sre", "data", "ml", "client", "security", "qa", "research"]:
        assert c in CATEGORIES


def test_title_rules():
    assert classify("Backend Software Engineer - Ads") == "backend"
    assert classify("Frontend Engineer (React)") == "frontend"
    assert classify("Site Reliability Engineer") == "sre"
    assert classify("Data Engineer - Data Platform") == "data"
    assert classify("Machine Learning Engineer, Recommendation") == "ml"
    assert classify("iOS Engineer") == "client"
    assert classify("Android Developer") == "client"
    assert classify("Security Engineer - Trust") == "security"
    assert classify("QA Automation Engineer") == "qa"
    assert classify("Research Scientist - LLM") == "research"


def test_title_beats_body_and_body_fallback():
    # 标题明确时不被正文干扰
    assert classify("Frontend Engineer", "we use Kubernetes and Go") == "frontend"
    # 标题含糊（Software Engineer）时看正文
    assert classify("Software Engineer", "Build web UI with React, TypeScript, CSS") == "frontend"
    assert classify("Software Engineer", "") == "other"


def test_extract_skills_dict_and_rules():
    s = extract_skills("Proficient in Go, Python, k8s and PostgreSQL; C++ a plus. Golang ok.")
    assert {"go", "python", "kubernetes", "postgresql", "c++"} <= set(s)
    # 不误报：'going' 不是 go，'JavaScript' 不算 java
    assert "go" not in extract_skills("We are going places")
    assert extract_skills("JavaScript expert") == ["javascript"]


def test_macro_f1():
    assert macro_f1(["a", "b"], ["a", "b"]) == 1.0
    assert macro_f1(["a", "a"], ["a", "b"]) < 1.0
