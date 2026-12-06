// Package model 定义采集侧的岗位与任务结构。
package model

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"slices"
	"strings"
	"time"
)

// Job 是适配器归一化后的岗位，字段与 contracts 的 jobpulse.v1.Job 对应。
type Job struct {
	Source      string
	SourceJobID string
	Code        string
	Title       string
	Cities      []string
	State       string
	Country     string
	Category    string
	RecruitType string
	Description string
	Requirement string
	URL         string
	PublishedAt *time.Time
}

// Key 返回全局唯一键 <source>:<source_job_id>。
func (j Job) Key() string { return j.Source + ":" + j.SourceJobID }

func sortedCities(c []string) []string {
	s := slices.Clone(c)
	slices.Sort(s)
	return s
}

// fields 返回参与内容哈希的字段（有序）。时间戳不参与，避免只改了更新时间也算修改。
func (j Job) fields() [][2]string {
	return [][2]string{
		{"code", j.Code}, {"title", j.Title}, {"cities", strings.Join(sortedCities(j.Cities), "\x1f")},
		{"state", j.State}, {"country", j.Country}, {"category", j.Category},
		{"recruit_type", j.RecruitType}, {"description", j.Description},
		{"requirement", j.Requirement}, {"url", j.URL},
	}
}

// ContentHash 是岗位内容的 sha256（十六进制）。
func (j Job) ContentHash() string {
	h := sha256.New()
	for _, f := range j.fields() {
		fmt.Fprintf(h, "%s=%d:%s\x1e", f[0], len(f[1]), f[1])
	}
	return hex.EncodeToString(h.Sum(nil))
}

// ChangedFields 返回 old→new 之间内容不同的字段名。
func ChangedFields(old, cur Job) []string {
	of, nf := old.fields(), cur.fields()
	var out []string
	for i := range of {
		if of[i][1] != nf[i][1] {
			out = append(out, of[i][0])
		}
	}
	return out
}

// Task 是调度器写入 Kafka 的一个“公司 × 页”任务。
type Task struct {
	Source string `json:"source"`
	Page   int    `json:"page"`
	RunID  string `json:"run_id"`
}

// Key 是 lease 与 fencing 使用的任务键。
func (t Task) Key() string { return fmt.Sprintf("%s:page:%d", t.Source, t.Page) }

func (t Task) Marshal() ([]byte, error) { return json.Marshal(t) }

func ParseTask(b []byte) (Task, error) {
	var t Task
	if err := json.Unmarshal(b, &t); err != nil {
		return t, err
	}
	if t.Source == "" || t.Page < 1 {
		return t, errors.New("task: source 为空或 page < 1")
	}
	return t, nil
}

// ErrFenced 表示写入携带的 fencing token 已过期（lease 已被更新的持有者接管）。
var ErrFenced = errors.New("fenced: lease token 已过期，拒绝写入")
