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


def test_non_engineering_gate_and_team_suffix():
    # 标题里有 AI/安全 等字样但岗位本身是产品/运营/销售 → other
    assert classify("AI产品经理-抖音电商") == "other"
    assert classify("Account Executive - Innovative Technical Sales (AI)") == "other"
    assert classify("风控情报运营专家-TikTok Shop") == "other"
    # 团队后缀里的「安全」不应盖过岗位本身
    assert classify("大模型算法应用开发实习生 - TikTok内容安全平台") == "ml"
    assert classify("测试开发实习生-国际化内容安全平台") == "qa"
    assert classify("Datacenter Operations Engineer (DCO)") == "sre"
    assert classify("Research Intern - AI Software Systems") == "research"
    assert classify("用户产品数据分析实习生 - TikTok Shop") == "data"
    assert classify("AI全栈开发实习生-抖音直播") == "frontend"


def test_go_false_positives():
    assert "go" not in extract_skills("drive go-to-market execution, go to market contracts")
    assert "go" not in extract_skills("TikTok GO is a local services app")
    assert "go" in extract_skills("熟悉C++/Go/Java")
