package rediscache

import (
	"context"
	"encoding/json"
	"errors"
	"log/slog"
	"sync"
	"time"

	"github.com/mipt-masters/expense-analytics/internal/domain"
	"github.com/redis/go-redis/v9"
)

const (
	defaultDialTimeout  = 200 * time.Millisecond
	defaultReadTimeout  = 150 * time.Millisecond
	defaultWriteTimeout = 150 * time.Millisecond
	failCooldown        = 2 * time.Second
	invalidateRetries   = 2
)

var errCacheUnavailable = errors.New("redis cache unavailable")

// Options configures a lazy Redis cache client.
type Options struct {
	Addr         string
	DB           int
	Password     string
	DialTimeout  time.Duration
	ReadTimeout  time.Duration
	WriteTimeout time.Duration
	VersionTTL   time.Duration
	Log          *slog.Logger
}

// ReportCache is an optional Redis cache. Connection is lazy: a down Redis
// does not prevent process start, and cache misses fall back to PostgreSQL.
type ReportCache struct {
	client     *redis.Client
	log        *slog.Logger
	cmdTimeout time.Duration
	versionTTL time.Duration
	metrics    counters

	mu               sync.Mutex
	unavailableUntil time.Time
	dirtyUsers       map[string]struct{}
}

func New(opts Options) *ReportCache {
	if opts.DialTimeout <= 0 {
		opts.DialTimeout = defaultDialTimeout
	}
	if opts.ReadTimeout <= 0 {
		opts.ReadTimeout = defaultReadTimeout
	}
	if opts.WriteTimeout <= 0 {
		opts.WriteTimeout = defaultWriteTimeout
	}
	if opts.VersionTTL <= 0 {
		opts.VersionTTL = 25 * time.Hour
	}
	log := opts.Log
	if log == nil {
		log = slog.Default()
	}

	client := redis.NewClient(&redis.Options{
		Addr:         opts.Addr,
		DB:           opts.DB,
		Password:     opts.Password,
		DialTimeout:  opts.DialTimeout,
		ReadTimeout:  opts.ReadTimeout,
		WriteTimeout: opts.WriteTimeout,
		PoolTimeout:  opts.DialTimeout + opts.ReadTimeout,
		MaxRetries:   -1, // 0 means default 3 retries in go-redis
	})

	return &ReportCache{
		client:     client,
		log:        log,
		cmdTimeout: opts.DialTimeout + opts.ReadTimeout,
		versionTTL: opts.VersionTTL,
		dirtyUsers: make(map[string]struct{}),
	}
}

func (c *ReportCache) Version(ctx context.Context, userID string) (int64, error) {
	if err := c.flushDirty(ctx, userID); err != nil {
		c.metrics.readErrors.Add(1)
		return 0, err
	}
	if c.skip() {
		c.metrics.readErrors.Add(1)
		return 0, errCacheUnavailable
	}
	parent := ctx
	ctx, cancel := c.withTimeout(ctx)
	defer cancel()

	n, err := c.client.Get(ctx, domain.CacheVersionKey(userID)).Int64()
	if err == redis.Nil {
		c.noteOK()
		return 0, nil
	}
	if err != nil {
		c.noteErr(parent, err)
		c.metrics.readErrors.Add(1)
		return 0, err
	}
	c.noteOK()
	c.touchVersion(ctx, userID)
	return n, nil
}

func (c *ReportCache) Get(ctx context.Context, key string) (*domain.SummaryReport, bool, error) {
	raw, hit, err := c.getBytes(ctx, key)
	if err != nil || !hit {
		return nil, false, err
	}
	var report domain.SummaryReport
	if err := json.Unmarshal(raw, &report); err != nil {
		c.metrics.readErrors.Add(1)
		if delErr := c.Del(ctx, key); delErr != nil {
			c.log.Warn("failed to delete corrupt report cache key", "err", delErr, "key", key)
		}
		return nil, false, err
	}
	c.metrics.hits.Add(1)
	return &report, true, nil
}

func (c *ReportCache) Set(ctx context.Context, key string, report domain.SummaryReport, ttl time.Duration) error {
	raw, err := json.Marshal(report)
	if err != nil {
		c.metrics.writeErrors.Add(1)
		return err
	}
	return c.setBytes(ctx, key, raw, ttl)
}

func (c *ReportCache) GetBudgets(ctx context.Context, key string) ([]domain.Budget, bool, error) {
	raw, hit, err := c.getBytes(ctx, key)
	if err != nil || !hit {
		return nil, false, err
	}
	var budgets []domain.Budget
	if err := json.Unmarshal(raw, &budgets); err != nil {
		c.metrics.readErrors.Add(1)
		if delErr := c.Del(ctx, key); delErr != nil {
			c.log.Warn("failed to delete corrupt budget cache key", "err", delErr, "key", key)
		}
		return nil, false, err
	}
	c.metrics.hits.Add(1)
	return budgets, true, nil
}

func (c *ReportCache) SetBudgets(ctx context.Context, key string, budgets []domain.Budget, ttl time.Duration) error {
	raw, err := json.Marshal(budgets)
	if err != nil {
		c.metrics.writeErrors.Add(1)
		return err
	}
	return c.setBytes(ctx, key, raw, ttl)
}

func (c *ReportCache) Del(ctx context.Context, keys ...string) error {
	if len(keys) == 0 {
		return nil
	}
	if c.skip() {
		c.metrics.invalidateErrors.Add(1)
		return errCacheUnavailable
	}
	parent := context.WithoutCancel(ctx)
	ctx, cancel := c.withTimeout(parent)
	defer cancel()
	if err := c.client.Del(ctx, keys...).Err(); err != nil {
		c.noteErr(parent, err)
		c.metrics.invalidateErrors.Add(1)
		return err
	}
	c.noteOK()
	return nil
}

func (c *ReportCache) InvalidateUser(ctx context.Context, userID string) error {
	ctx = context.WithoutCancel(ctx)
	var err error
	for attempt := 0; attempt < invalidateRetries; attempt++ {
		err = c.incrVersion(ctx, userID)
		if err == nil {
			return nil
		}
	}
	c.markDirty(userID)
	c.metrics.invalidateErrors.Add(1)
	return err
}

func (c *ReportCache) Metrics() Metrics {
	return c.metrics.snapshot(true)
}

func (c *ReportCache) Close() error {
	if c.client == nil {
		return nil
	}
	return c.client.Close()
}

func (c *ReportCache) getBytes(ctx context.Context, key string) ([]byte, bool, error) {
	if c.skip() {
		c.metrics.readErrors.Add(1)
		return nil, false, errCacheUnavailable
	}
	parent := ctx
	ctx, cancel := c.withTimeout(ctx)
	defer cancel()

	raw, err := c.client.Get(ctx, key).Bytes()
	if err == redis.Nil {
		c.noteOK()
		c.metrics.misses.Add(1)
		return nil, false, nil
	}
	if err != nil {
		c.noteErr(parent, err)
		c.metrics.readErrors.Add(1)
		return nil, false, err
	}
	c.noteOK()
	return raw, true, nil
}

func (c *ReportCache) setBytes(ctx context.Context, key string, raw []byte, ttl time.Duration) error {
	if c.skip() {
		c.metrics.writeErrors.Add(1)
		return errCacheUnavailable
	}
	parent := ctx
	ctx, cancel := c.withTimeout(ctx)
	defer cancel()
	if err := c.client.Set(ctx, key, raw, ttl).Err(); err != nil {
		c.noteErr(parent, err)
		c.metrics.writeErrors.Add(1)
		return err
	}
	c.noteOK()
	return nil
}

func (c *ReportCache) incrVersion(ctx context.Context, userID string) error {
	parent := ctx
	ctx, cancel := c.withTimeout(ctx)
	defer cancel()
	key := domain.CacheVersionKey(userID)
	pipe := c.client.TxPipeline()
	pipe.Incr(ctx, key)
	pipe.Expire(ctx, key, c.versionTTL)
	if _, err := pipe.Exec(ctx); err != nil {
		c.noteErr(parent, err)
		return err
	}
	c.noteOK()
	c.clearDirty(userID)
	return nil
}

func (c *ReportCache) touchVersion(ctx context.Context, userID string) {
	if err := c.client.Expire(ctx, domain.CacheVersionKey(userID), c.versionTTL).Err(); err != nil {
		c.log.Warn("cache version expire failed", "err", err, "user_id", userID)
	}
}

func (c *ReportCache) flushDirty(ctx context.Context, userID string) error {
	if !c.isDirty(userID) {
		return nil
	}
	if err := c.incrVersion(context.WithoutCancel(ctx), userID); err != nil {
		return err
	}
	return nil
}

func (c *ReportCache) withTimeout(ctx context.Context) (context.Context, context.CancelFunc) {
	if c.cmdTimeout <= 0 {
		return context.WithCancel(ctx)
	}
	return context.WithTimeout(ctx, c.cmdTimeout)
}

func (c *ReportCache) skip() bool {
	c.mu.Lock()
	defer c.mu.Unlock()
	return time.Now().Before(c.unavailableUntil)
}

func (c *ReportCache) noteErr(ctx context.Context, err error) {
	if err == nil || errors.Is(err, redis.Nil) || errors.Is(err, context.Canceled) {
		return
	}
	if ctx != nil && ctx.Err() != nil {
		return
	}
	c.mu.Lock()
	c.unavailableUntil = time.Now().Add(failCooldown)
	c.mu.Unlock()
	c.log.Warn("redis cache unavailable, falling back to postgres", "err", err)
}

func (c *ReportCache) noteOK() {
	c.mu.Lock()
	c.unavailableUntil = time.Time{}
	c.mu.Unlock()
}

func (c *ReportCache) markDirty(userID string) {
	c.mu.Lock()
	c.dirtyUsers[userID] = struct{}{}
	c.mu.Unlock()
}

func (c *ReportCache) clearDirty(userID string) {
	c.mu.Lock()
	delete(c.dirtyUsers, userID)
	c.mu.Unlock()
}

func (c *ReportCache) isDirty(userID string) bool {
	c.mu.Lock()
	defer c.mu.Unlock()
	_, ok := c.dirtyUsers[userID]
	return ok
}
