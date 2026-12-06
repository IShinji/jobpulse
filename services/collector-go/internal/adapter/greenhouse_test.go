package adapter

import (
	"context"
	"errors"
	"net/http"
	"net/http/httptest"
	"testing"
	"time"
)

const ghFixture = `{"jobs":[
 {"id":101,"title":"Backend Engineer","absolute_url":"https://jobs.example.org/101","updated_at":"2026-11-01T10:00:00-05:00",
  "location":{"name":"Remote; Seattle"},"content":"&lt;p&gt;Build &amp;amp; ship&lt;/p&gt;","departments":[{"name":"Engineering"}]},
 {"id":102,"title":"Designer","absolute_url":"https://jobs.example.org/102","location":{"name":"NYC"},"content":"","departments":[]}
],"meta":{"total":2}}`

func TestGreenhouseFetchPage(t *testing.T) {
	var gotPath, gotQuery string
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		gotPath, gotQuery = r.URL.Path, r.URL.RawQuery
		w.Write([]byte(ghFixture))
	}))
	defer srv.Close()
	g := NewGreenhouse("acme", "acmeboard", srv.URL, srv.Client())
	if g.Source() != "acme" {
		t.Fatal(g.Source())
	}
	p, err := g.FetchPage(context.Background(), 1)
	if err != nil {
		t.Fatal(err)
	}
	if gotPath != "/v1/boards/acmeboard/jobs" || gotQuery != "content=true" {
		t.Fatalf("path=%s q=%s", gotPath, gotQuery)
	}
	if !p.Complete || len(p.Jobs) != 2 {
		t.Fatalf("page=%+v", p)
	}
	j := p.Jobs[0]
	if j.SourceJobID != "101" || j.Source != "acme" || j.Category != "Engineering" || j.URL != "https://jobs.example.org/101" {
		t.Fatalf("job=%+v", j)
	}
	if len(j.Cities) != 2 || j.Cities[1] != "Seattle" {
		t.Fatalf("cities=%v", j.Cities)
	}
	if j.Description != "Build & ship" {
		t.Fatalf("desc=%q", j.Description)
	}
	if j.PublishedAt == nil || !j.PublishedAt.Equal(time.Date(2026, 11, 1, 15, 0, 0, 0, time.UTC)) {
		t.Fatalf("published=%v", j.PublishedAt)
	}
	if n := g.Pages(); n != 1 {
		t.Fatalf("pages=%d", n)
	}
}

func TestGreenhouseThrottledStatuses(t *testing.T) {
	for _, code := range []int{http.StatusTooManyRequests, http.StatusForbidden} {
		srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
			w.Header().Set("Retry-After", "7")
			w.WriteHeader(code)
		}))
		g := NewGreenhouse("acme", "b", srv.URL, srv.Client())
		_, err := g.FetchPage(context.Background(), 1)
		srv.Close()
		var te *ThrottledError
		if !errors.As(err, &te) || te.Status != code || te.RetryAfter != 7*time.Second {
			t.Fatalf("code %d: err=%v", code, err)
		}
	}
}

func TestGreenhouseServerErrorNotThrottled(t *testing.T) {
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) { w.WriteHeader(500) }))
	defer srv.Close()
	_, err := NewGreenhouse("acme", "b", srv.URL, srv.Client()).FetchPage(context.Background(), 1)
	var te *ThrottledError
	if err == nil || errors.As(err, &te) {
		t.Fatalf("err=%v", err)
	}
}

func TestPageOutOfRangeIsEmptyIncomplete(t *testing.T) {
	g := NewGreenhouse("acme", "b", "http://203.0.113.1", nil)
	p, err := g.FetchPage(context.Background(), 2)
	if err != nil || len(p.Jobs) != 0 || p.Complete {
		t.Fatalf("p=%+v err=%v", p, err)
	}
}
