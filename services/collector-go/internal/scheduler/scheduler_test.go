package scheduler

import (
	"context"
	"testing"

	"github.com/IShinji/jobpulse/services/collector-go/internal/adapter"
	"github.com/IShinji/jobpulse/services/collector-go/internal/model"
)

type pagesAdapter struct {
	src string
	n   int
}

func (p pagesAdapter) Source() string { return p.src }
func (p pagesAdapter) Pages() int     { return p.n }
func (p pagesAdapter) FetchPage(context.Context, int) (adapter.Page, error) {
	return adapter.Page{}, nil
}

type rec struct{ topic, key, val string }
type fakeProducer struct{ got []rec }

func (f *fakeProducer) Send(ctx context.Context, topic string, key, value []byte) error {
	f.got = append(f.got, rec{topic, string(key), string(value)})
	return nil
}

func TestScheduleCompanyTimesPage(t *testing.T) {
	p := &fakeProducer{}
	n, err := Schedule(context.Background(), p, "tasks", "run-1",
		[]adapter.Adapter{pagesAdapter{"a", 2}, pagesAdapter{"b", 1}})
	if err != nil || n != 3 || len(p.got) != 3 {
		t.Fatalf("n=%d err=%v got=%v", n, err, p.got)
	}
	want := []model.Task{{Source: "a", Page: 1, RunID: "run-1"}, {Source: "a", Page: 2, RunID: "run-1"}, {Source: "b", Page: 1, RunID: "run-1"}}
	for i, r := range p.got {
		tk, err := model.ParseTask([]byte(r.val))
		if err != nil || tk != want[i] || r.topic != "tasks" || r.key != tk.Key() {
			t.Fatalf("#%d rec=%+v task=%+v", i, r, tk)
		}
	}
}
