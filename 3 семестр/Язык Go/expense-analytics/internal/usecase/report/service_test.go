package report_test

import (
	"context"
	"sync"
	"testing"
	"time"

	"github.com/mipt-masters/expense-analytics/internal/domain"
	"github.com/mipt-masters/expense-analytics/internal/usecase/report"
)

type memTxRepo struct {
	spent map[string]float64
}

func (m *memTxRepo) Create(context.Context, domain.Transaction) error { return nil }
func (m *memTxRepo) List(context.Context, string, *time.Time, *time.Time, int, int) ([]domain.Transaction, error) {
	return nil, nil
}
func (m *memTxRepo) SumByCategory(context.Context, string, string, time.Time, time.Time) (float64, error) {
	return 0, nil
}
func (m *memTxRepo) SumAllByCategory(context.Context, string, time.Time, time.Time) (map[string]float64, error) {
	out := make(map[string]float64, len(m.spent))
	for k, v := range m.spent {
		out[k] = v
	}
	return out, nil
}

type memBudgetRepo struct {
	items []domain.Budget
}

func (m *memBudgetRepo) Upsert(context.Context, domain.Budget) (domain.Budget, error) {
	return domain.Budget{}, nil
}
func (m *memBudgetRepo) List(context.Context, string) ([]domain.Budget, error) {
	return m.items, nil
}
func (m *memBudgetRepo) GetByCategory(context.Context, string, string) (*domain.Budget, error) {
	return nil, nil
}

type memCache struct {
	mu       sync.Mutex
	reports  map[string]domain.SummaryReport
	versions map[string]int64
	failVer  bool
}

func newMemCache() *memCache {
	return &memCache{
		reports:  map[string]domain.SummaryReport{},
		versions: map[string]int64{},
	}
}

func (c *memCache) Version(_ context.Context, userID string) (int64, error) {
	c.mu.Lock()
	defer c.mu.Unlock()
	if c.failVer {
		return 0, context.DeadlineExceeded
	}
	return c.versions[userID], nil
}

func (c *memCache) Get(_ context.Context, key string) (*domain.SummaryReport, bool, error) {
	c.mu.Lock()
	defer c.mu.Unlock()
	report, ok := c.reports[key]
	if !ok {
		return nil, false, nil
	}
	cp := report
	return &cp, true, nil
}

func (c *memCache) Set(_ context.Context, key string, report domain.SummaryReport, _ time.Duration) error {
	c.mu.Lock()
	defer c.mu.Unlock()
	c.reports[key] = report
	return nil
}

func (c *memCache) GetBudgets(context.Context, string) ([]domain.Budget, bool, error) {
	return nil, false, nil
}
func (c *memCache) SetBudgets(context.Context, string, []domain.Budget, time.Duration) error {
	return nil
}
func (c *memCache) Del(context.Context, ...string) error { return nil }
func (c *memCache) InvalidateUser(_ context.Context, userID string) error {
	c.mu.Lock()
	defer c.mu.Unlock()
	c.versions[userID]++
	return nil
}

func TestSummary_CachesByVersionAndFallsBackOnVersionError(t *testing.T) {
	t.Parallel()

	txs := &memTxRepo{spent: map[string]float64{"food": 40}}
	budgets := &memBudgetRepo{items: []domain.Budget{{UserID: "u1", Category: "food", LimitAmount: 100}}}
	cache := newMemCache()
	svc := report.NewService(txs, budgets, cache, time.Minute, nil)

	from := time.Date(2024, 5, 1, 0, 0, 0, 0, time.UTC)
	to := time.Date(2024, 5, 31, 0, 0, 0, 0, time.UTC)

	first, err := svc.Summary(context.Background(), "u1", from, to)
	if err != nil {
		t.Fatal(err)
	}
	if first.CacheHit || first.TotalSpent != 40 {
		t.Fatalf("first report: %+v", first)
	}

	second, err := svc.Summary(context.Background(), "u1", from, to)
	if err != nil {
		t.Fatal(err)
	}
	if !second.CacheHit || second.TotalSpent != 40 {
		t.Fatalf("cached report: %+v", second)
	}

	if err := cache.InvalidateUser(context.Background(), "u1"); err != nil {
		t.Fatal(err)
	}
	third, err := svc.Summary(context.Background(), "u1", from, to)
	if err != nil {
		t.Fatal(err)
	}
	if third.CacheHit {
		t.Fatal("expected miss after version bump")
	}

	cache.failVer = true
	fourth, err := svc.Summary(context.Background(), "u1", from, to)
	if err != nil {
		t.Fatal(err)
	}
	if fourth.CacheHit || fourth.TotalSpent != 40 {
		t.Fatalf("fallback report: %+v", fourth)
	}
}
