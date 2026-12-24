package rediscache

import (
	"context"
	"time"

	"github.com/mipt-masters/expense-analytics/internal/domain"
)

// NoopCache disables Redis entirely. All reads miss and writes succeed.
type NoopCache struct {
	metrics counters
}

func NewNoop() *NoopCache {
	return &NoopCache{}
}

func (c *NoopCache) Version(context.Context, string) (int64, error) { return 0, nil }

func (c *NoopCache) Get(context.Context, string) (*domain.SummaryReport, bool, error) {
	c.metrics.misses.Add(1)
	return nil, false, nil
}

func (c *NoopCache) Set(context.Context, string, domain.SummaryReport, time.Duration) error {
	return nil
}

func (c *NoopCache) GetBudgets(context.Context, string) ([]domain.Budget, bool, error) {
	c.metrics.misses.Add(1)
	return nil, false, nil
}

func (c *NoopCache) SetBudgets(context.Context, string, []domain.Budget, time.Duration) error {
	return nil
}

func (c *NoopCache) Del(context.Context, ...string) error { return nil }

func (c *NoopCache) InvalidateUser(context.Context, string) error { return nil }

func (c *NoopCache) Metrics() Metrics { return c.metrics.snapshot(false) }

func (c *NoopCache) Close() error { return nil }
