package budget_test

import (
	"context"
	"sync"
	"testing"
	"time"

	"github.com/mipt-masters/expense-analytics/internal/domain"
	"github.com/mipt-masters/expense-analytics/internal/usecase/budget"
)

type memBudgetRepo struct {
	mu    sync.Mutex
	items map[string]domain.Budget
	lists int
}

func (m *memBudgetRepo) Upsert(_ context.Context, b domain.Budget) (domain.Budget, error) {
	m.mu.Lock()
	defer m.mu.Unlock()
	m.items[b.UserID+":"+b.Category] = b
	return b, nil
}

func (m *memBudgetRepo) List(_ context.Context, userID string) ([]domain.Budget, error) {
	m.mu.Lock()
	defer m.mu.Unlock()
	m.lists++
	out := make([]domain.Budget, 0)
	for _, item := range m.items {
		if item.UserID == userID {
			out = append(out, item)
		}
	}
	return out, nil
}

func (m *memBudgetRepo) GetByCategory(_ context.Context, userID, category string) (*domain.Budget, error) {
	m.mu.Lock()
	defer m.mu.Unlock()
	b, ok := m.items[userID+":"+category]
	if !ok {
		return nil, nil
	}
	cp := b
	return &cp, nil
}

type memCache struct {
	mu       sync.Mutex
	reports  map[string]domain.SummaryReport
	budgets  map[string][]domain.Budget
	versions map[string]int64
}

func newMemCache() *memCache {
	return &memCache{
		reports:  map[string]domain.SummaryReport{},
		budgets:  map[string][]domain.Budget{},
		versions: map[string]int64{},
	}
}

func (c *memCache) Version(_ context.Context, userID string) (int64, error) {
	c.mu.Lock()
	defer c.mu.Unlock()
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

func (c *memCache) GetBudgets(_ context.Context, key string) ([]domain.Budget, bool, error) {
	c.mu.Lock()
	defer c.mu.Unlock()
	items, ok := c.budgets[key]
	if !ok {
		return nil, false, nil
	}
	out := make([]domain.Budget, len(items))
	copy(out, items)
	return out, true, nil
}

func (c *memCache) SetBudgets(_ context.Context, key string, budgets []domain.Budget, _ time.Duration) error {
	c.mu.Lock()
	defer c.mu.Unlock()
	cp := make([]domain.Budget, len(budgets))
	copy(cp, budgets)
	c.budgets[key] = cp
	return nil
}

func (c *memCache) Del(_ context.Context, keys ...string) error {
	c.mu.Lock()
	defer c.mu.Unlock()
	for _, key := range keys {
		delete(c.budgets, key)
		delete(c.reports, key)
	}
	return nil
}

func (c *memCache) InvalidateUser(_ context.Context, userID string) error {
	c.mu.Lock()
	defer c.mu.Unlock()
	c.versions[userID]++
	return nil
}

func TestList_UsesCacheAfterFirstRead(t *testing.T) {
	t.Parallel()

	repo := &memBudgetRepo{items: map[string]domain.Budget{
		"u1:food": {UserID: "u1", Category: "food", LimitAmount: 100, Period: "monthly"},
	}}
	cache := newMemCache()
	svc := budget.NewService(repo, cache, 20*time.Second, nil)

	first, err := svc.List(context.Background(), "u1")
	if err != nil {
		t.Fatal(err)
	}
	if len(first) != 1 || repo.lists != 1 {
		t.Fatalf("first list: items=%d repo.lists=%d", len(first), repo.lists)
	}

	second, err := svc.List(context.Background(), "u1")
	if err != nil {
		t.Fatal(err)
	}
	if len(second) != 1 || repo.lists != 1 {
		t.Fatalf("cached list: items=%d repo.lists=%d", len(second), repo.lists)
	}
}

func TestUpsert_DeletesBudgetsCache(t *testing.T) {
	t.Parallel()

	repo := &memBudgetRepo{items: map[string]domain.Budget{}}
	cache := newMemCache()
	svc := budget.NewService(repo, cache, 20*time.Second, nil)

	if _, err := svc.List(context.Background(), "u1"); err != nil {
		t.Fatal(err)
	}
	if _, err := svc.Upsert(context.Background(), domain.UpsertBudgetInput{
		UserID: "u1", Category: "food", LimitAmount: 250, Period: "monthly",
	}); err != nil {
		t.Fatal(err)
	}

	version, err := cache.Version(context.Background(), "u1")
	if err != nil {
		t.Fatal(err)
	}
	if version != 1 {
		t.Fatalf("expected cache version 1 after upsert, got %d", version)
	}
	if _, ok, err := cache.GetBudgets(context.Background(), domain.BudgetsCacheKey("u1", version)); err != nil {
		t.Fatal(err)
	} else if ok {
		t.Fatal("expected budgets cache miss after version bump")
	}

	items, err := svc.List(context.Background(), "u1")
	if err != nil {
		t.Fatal(err)
	}
	if len(items) != 1 || items[0].LimitAmount != 250 {
		t.Fatalf("got %+v", items)
	}
	if repo.lists != 2 {
		t.Fatalf("expected repository reload after invalidation, lists=%d", repo.lists)
	}
}
