package model

import "testing"

func TestContentHashStableAndSensitive(t *testing.T) {
	a := Job{Source: "acme", SourceJobID: "1", Title: "SWE", Cities: []string{"B", "A"}, Description: "d"}
	b := a
	b.Cities = []string{"A", "B"}
	if a.ContentHash() != b.ContentHash() {
		t.Fatal("城市顺序不应影响哈希")
	}
	c := a
	c.Description = "d2"
	if a.ContentHash() == c.ContentHash() {
		t.Fatal("JD 改动必须改变哈希")
	}
	if got := a.Key(); got != "acme:1" {
		t.Fatalf("key=%q", got)
	}
}

func TestChangedFields(t *testing.T) {
	a := Job{Title: "SWE", Description: "d", Cities: []string{"A"}}
	b := Job{Title: "SWE II", Description: "d", Cities: []string{"A", "B"}}
	got := ChangedFields(a, b)
	if len(got) != 2 || got[0] != "title" || got[1] != "cities" {
		t.Fatalf("got %v", got)
	}
}

func TestTaskRoundTrip(t *testing.T) {
	tk := Task{Source: "acme", Page: 2, RunID: "r1"}
	b, err := tk.Marshal()
	if err != nil {
		t.Fatal(err)
	}
	back, err := ParseTask(b)
	if err != nil || back != tk {
		t.Fatalf("back=%v err=%v", back, err)
	}
	if tk.Key() != "acme:page:2" {
		t.Fatalf("key=%s", tk.Key())
	}
	if _, err := ParseTask([]byte("{}")); err == nil {
		t.Fatal("缺 source 应报错")
	}
}
