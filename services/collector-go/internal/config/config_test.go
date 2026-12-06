package config

import "testing"

func TestAdaptersFromEnv(t *testing.T) {
	t.Setenv("GREENHOUSE_BASE_URL", "http://203.0.113.10")
	t.Setenv("GREENHOUSE_BOARDS", "Acme=acmeboard, Beta=betaboard")
	ads, err := Adapters()
	if err != nil || len(ads) != 2 || ads[0].Source() != "Acme" || ads[1].Source() != "Beta" {
		t.Fatalf("ads=%v err=%v", ads, err)
	}
	t.Setenv("GREENHOUSE_BOARDS", "bad")
	if _, err := Adapters(); err == nil {
		t.Fatal("格式错误应报错")
	}
	t.Setenv("GREENHOUSE_BOARDS", "a=b")
	t.Setenv("GREENHOUSE_BASE_URL", "")
	if _, err := Adapters(); err == nil {
		t.Fatal("缺 base url 应报错")
	}
}
