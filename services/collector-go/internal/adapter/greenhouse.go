package adapter

import (
	"context"
	"encoding/json"
	"fmt"
	"html"
	"net/http"
	"net/url"
	"regexp"
	"strings"
	"time"

	"github.com/IShinji/jobpulse/services/collector-go/internal/model"
)

// Greenhouse 读取 Greenhouse 公开 job board API（GET {base}/v1/boards/{board}/jobs?content=true）。
// 该接口一次返回全部在线岗位，所以只有 1 页且 Complete=true。
type Greenhouse struct {
	source, board, base string
	client              *http.Client
}

func NewGreenhouse(source, board, baseURL string, client *http.Client) *Greenhouse {
	if client == nil {
		client = &http.Client{Timeout: 30 * time.Second}
	}
	return &Greenhouse{source: source, board: board, base: strings.TrimRight(baseURL, "/"), client: client}
}

func (g *Greenhouse) Source() string { return g.source }
func (g *Greenhouse) Pages() int     { return 1 }

type ghResp struct {
	Jobs []struct {
		ID          int64  `json:"id"`
		Title       string `json:"title"`
		AbsoluteURL string `json:"absolute_url"`
		UpdatedAt   string `json:"updated_at"`
		Content     string `json:"content"`
		Location    struct {
			Name string `json:"name"`
		} `json:"location"`
		Departments []struct {
			Name string `json:"name"`
		} `json:"departments"`
	} `json:"jobs"`
}

var tagRe = regexp.MustCompile(`<[^>]*>`)

// stripHTML 处理 Greenhouse 的转义 HTML：先反转义一次得到 HTML，去标签后再反转义实体。
func stripHTML(s string) string {
	s = html.UnescapeString(s)
	s = tagRe.ReplaceAllString(s, " ")
	return strings.Join(strings.Fields(html.UnescapeString(s)), " ")
}

func (g *Greenhouse) FetchPage(ctx context.Context, page int) (Page, error) {
	if page != 1 {
		return Page{}, nil
	}
	u := fmt.Sprintf("%s/v1/boards/%s/jobs?content=true", g.base, url.PathEscape(g.board))
	req, err := http.NewRequestWithContext(ctx, http.MethodGet, u, nil)
	if err != nil {
		return Page{}, err
	}
	req.Header.Set("User-Agent", "jobpulse-collector/0.1")
	resp, err := g.client.Do(req)
	if err != nil {
		return Page{}, err
	}
	defer resp.Body.Close()
	if err := checkStatus(resp); err != nil {
		return Page{}, err
	}
	var body ghResp
	if err := json.NewDecoder(resp.Body).Decode(&body); err != nil {
		return Page{}, fmt.Errorf("greenhouse: 解析失败: %w", err)
	}
	out := Page{Complete: true}
	for _, j := range body.Jobs {
		mj := model.Job{
			Source: g.source, SourceJobID: fmt.Sprint(j.ID), Title: j.Title,
			URL: j.AbsoluteURL, Description: stripHTML(j.Content),
		}
		for _, c := range strings.Split(j.Location.Name, ";") {
			if c = strings.TrimSpace(c); c != "" {
				mj.Cities = append(mj.Cities, c)
			}
		}
		if len(j.Departments) > 0 {
			mj.Category = j.Departments[0].Name
		}
		if t, err := time.Parse(time.RFC3339, j.UpdatedAt); err == nil {
			t = t.UTC()
			mj.PublishedAt = &t
		}
		out.Jobs = append(out.Jobs, mj)
	}
	return out, nil
}
