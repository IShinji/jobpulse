// Package config 从环境变量读取 collector 配置。
package config

import (
	"errors"
	"fmt"
	"os"
	"strconv"
	"strings"
	"time"

	"github.com/IShinji/jobpulse/services/collector-go/internal/adapter"
)

func Get(k, def string) string {
	if v := os.Getenv(k); v != "" {
		return v
	}
	return def
}

func Float(k string, def float64) float64 {
	if v, err := strconv.ParseFloat(os.Getenv(k), 64); err == nil {
		return v
	}
	return def
}

func Duration(k string, def time.Duration) time.Duration {
	if v, err := time.ParseDuration(os.Getenv(k)); err == nil {
		return v
	}
	return def
}

// Adapters 按 GREENHOUSE_BOARDS="来源名=board[,来源名=board]" 构造 Greenhouse 适配器；
// GREENHOUSE_BASE_URL 为 Greenhouse 公开 board API 的根地址（不写死在代码里）。
func Adapters() ([]adapter.Adapter, error) {
	boards := strings.TrimSpace(os.Getenv("GREENHOUSE_BOARDS"))
	if boards == "" {
		return nil, nil
	}
	base := os.Getenv("GREENHOUSE_BASE_URL")
	if base == "" {
		return nil, errors.New("config: 设置了 GREENHOUSE_BOARDS 但缺 GREENHOUSE_BASE_URL")
	}
	var out []adapter.Adapter
	for _, item := range strings.Split(boards, ",") {
		src, board, ok := strings.Cut(strings.TrimSpace(item), "=")
		if !ok || src == "" || board == "" {
			return nil, fmt.Errorf("config: GREENHOUSE_BOARDS 项格式应为 来源名=board: %q", item)
		}
		out = append(out, adapter.NewGreenhouse(src, board, base, nil))
	}
	return out, nil
}
