// Package adapter 定义岗位来源适配器：新增一家公司 = 一个适配器文件。
package adapter

import (
	"context"
	"fmt"
	"net/http"
	"strconv"
	"time"

	"github.com/IShinji/jobpulse/services/collector-go/internal/model"
)

// Page 是一页抓取结果。Complete=true 表示这一页给出了该来源的完整在线列表，
// 只有这时才允许把未出现的岗位标为下线（抓不全不标下线）。
type Page struct {
	Jobs     []model.Job
	Complete bool
}

// Adapter 是一家公司的采集适配器。
type Adapter interface {
	Source() string
	// Pages 返回调度器应切出的页数。
	Pages() int
	FetchPage(ctx context.Context, page int) (Page, error)
}

// ThrottledError 表示来源返回 429/403，调用方必须退避。
type ThrottledError struct {
	Status     int
	RetryAfter time.Duration
}

func (e *ThrottledError) Error() string {
	return fmt.Sprintf("被限流：HTTP %d，retry-after %s", e.Status, e.RetryAfter)
}

func checkStatus(resp *http.Response) error {
	switch {
	case resp.StatusCode == http.StatusTooManyRequests || resp.StatusCode == http.StatusForbidden:
		ra, _ := strconv.Atoi(resp.Header.Get("Retry-After"))
		return &ThrottledError{Status: resp.StatusCode, RetryAfter: time.Duration(ra) * time.Second}
	case resp.StatusCode != http.StatusOK:
		return fmt.Errorf("HTTP %d", resp.StatusCode)
	}
	return nil
}
