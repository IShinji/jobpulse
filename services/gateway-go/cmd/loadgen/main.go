// loadgen：固定并发的闭环压测器。每个请求一批 -batch 条岗位，key 全局唯一（不触发去重）。
// 输出一行 JSON：请求数、错误数、吞吐（req/s、jobs/s）、P50/P99（毫秒）。
package main

import (
	"bytes"
	"encoding/json"
	"flag"
	"fmt"
	"net/http"
	"os"
	"slices"
	"sync"
	"sync/atomic"
	"time"
)

func main() {
	url := flag.String("url", "http://127.0.0.1:3581/v1/jobs", "目标")
	conc := flag.Int("c", 32, "并发连接数")
	dur := flag.Duration("d", 20*time.Second, "持续时间")
	batch := flag.Int("batch", 20, "每请求条数")
	tag := flag.String("tag", "", "写进输出的标签")
	flag.Parse()

	cl := &http.Client{Transport: &http.Transport{MaxIdleConnsPerHost: *conc, MaxConnsPerHost: *conc}}
	desc := bytes.Repeat([]byte("x"), 1500) // 约等于一条真实 JD 的长度
	var seq atomic.Int64
	var errs atomic.Int64
	lat := make([][]time.Duration, *conc)
	deadline := time.Now().Add(*dur)
	var wg sync.WaitGroup
	start := time.Now()
	for w := range *conc {
		wg.Add(1)
		go func() {
			defer wg.Done()
			var buf bytes.Buffer
			for time.Now().Before(deadline) {
				buf.Reset()
				buf.WriteString(`{"jobs":[`)
				for i := range *batch {
					if i > 0 {
						buf.WriteByte(',')
					}
					n := seq.Add(1)
					src := fmt.Sprintf("src%d", n%8)
					fmt.Fprintf(&buf, `{"key":"%s:%d","source":"%s","source_job_id":"%d","title":"Software Engineer","cities":["Seattle"],"url":"https://jobs.example.org/%d","description":"%s"}`, src, n, src, n, n, desc)
				}
				buf.WriteString(`]}`)
				t0 := time.Now()
				resp, err := cl.Post(*url, "application/json", bytes.NewReader(buf.Bytes()))
				if err == nil {
					var out struct{ Accepted int }
					if json.NewDecoder(resp.Body).Decode(&out) != nil || resp.StatusCode != 200 || out.Accepted != *batch {
						errs.Add(1)
					}
					resp.Body.Close()
				} else {
					errs.Add(1)
				}
				lat[w] = append(lat[w], time.Since(t0))
			}
		}()
	}
	wg.Wait()
	el := time.Since(start).Seconds()
	all := slices.Concat(lat...)
	slices.Sort(all)
	if len(all) == 0 {
		fmt.Fprintln(os.Stderr, "没有完成任何请求")
		os.Exit(1)
	}
	pct := func(p float64) float64 { return float64(all[int(p*float64(len(all)-1))].Microseconds()) / 1000 }
	json.NewEncoder(os.Stdout).Encode(map[string]any{
		"tag": *tag, "requests": len(all), "errors": errs.Load(),
		"req_per_s": float64(len(all)) / el, "jobs_per_s": float64(len(all)**batch) / el,
		"p50_ms": pct(0.50), "p99_ms": pct(0.99),
	})
}
