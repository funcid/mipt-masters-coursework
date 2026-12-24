package rediscache_test

import (
	"context"
	"net/url"
	"os/exec"
	"testing"
	"time"

	rediscache "github.com/mipt-masters/expense-analytics/internal/adapter/redis"
	"github.com/mipt-masters/expense-analytics/internal/domain"
	goredis "github.com/redis/go-redis/v9"
	"github.com/testcontainers/testcontainers-go"
	tcredis "github.com/testcontainers/testcontainers-go/modules/redis"
	"github.com/testcontainers/testcontainers-go/wait"
)

func TestGet_UnavailableRedisFailsFast(t *testing.T) {
	t.Parallel()

	cache := rediscache.New(rediscache.Options{
		Addr:         "127.0.0.1:1",
		DialTimeout:  150 * time.Millisecond,
		ReadTimeout:  150 * time.Millisecond,
		WriteTimeout: 150 * time.Millisecond,
	})
	t.Cleanup(func() { _ = cache.Close() })

	start := time.Now()
	_, _, err := cache.Get(context.Background(), "missing")
	elapsed := time.Since(start)
	if err == nil {
		t.Fatal("expected error from unavailable redis")
	}
	if elapsed > time.Second {
		t.Fatalf("unavailable redis blocked for %s", elapsed)
	}
	if cache.Metrics().ReadErrors == 0 {
		t.Fatal("expected read_errors to be counted")
	}
}

func TestRedisCache_HitMissTTLAndInvalidation(t *testing.T) {
	requireDocker(t)
	ctx := context.Background()
	addr, terminate := startRedis(t, ctx)
	defer terminate()

	cache := newTestCache(addr)
	t.Cleanup(func() { _ = cache.Close() })

	version, err := cache.Version(ctx, "u1")
	if err != nil {
		t.Fatal(err)
	}
	key := domain.ReportSummaryCacheKey("u1", version, "2024-05-01", "2024-05-31")

	_, hit, err := cache.Get(ctx, key)
	if err != nil {
		t.Fatal(err)
	}
	if hit {
		t.Fatal("expected miss on empty cache")
	}

	report := domain.SummaryReport{TotalSpent: 42, CacheHit: false}
	if err := cache.Set(ctx, key, report, 800*time.Millisecond); err != nil {
		t.Fatal(err)
	}

	got, hit, err := cache.Get(ctx, key)
	if err != nil {
		t.Fatal(err)
	}
	if !hit || got == nil || got.TotalSpent != 42 {
		t.Fatalf("expected hit, got hit=%v report=%+v", hit, got)
	}

	time.Sleep(1100 * time.Millisecond)
	_, hit, err = cache.Get(ctx, key)
	if err != nil {
		t.Fatal(err)
	}
	if hit {
		t.Fatal("expected miss after TTL")
	}

	if err := cache.Set(ctx, key, report, time.Minute); err != nil {
		t.Fatal(err)
	}
	if err := cache.InvalidateUser(ctx, "u1"); err != nil {
		t.Fatal(err)
	}
	ttl, err := adminTTL(t, addr, domain.CacheVersionKey("u1"))
	if err != nil {
		t.Fatal(err)
	}
	if ttl <= 0 {
		t.Fatalf("version key ttl=%s, want positive expiry", ttl)
	}
	newVersion, err := cache.Version(ctx, "u1")
	if err != nil {
		t.Fatal(err)
	}
	if newVersion != version+1 {
		t.Fatalf("version=%d, want %d", newVersion, version+1)
	}
	_, hit, err = cache.Get(ctx, domain.ReportSummaryCacheKey("u1", newVersion, "2024-05-01", "2024-05-31"))
	if err != nil {
		t.Fatal(err)
	}
	if hit {
		t.Fatal("expected miss after invalidation")
	}

	metrics := cache.Metrics()
	if metrics.Hits == 0 || metrics.Misses == 0 {
		t.Fatalf("expected hit and miss counters, got %+v", metrics)
	}
}

func TestRedisCache_StoppedRedisFallsBackQuickly(t *testing.T) {
	requireDocker(t)
	ctx := context.Background()
	container, addr := startRedisContainer(t, ctx)
	cache := newTestCache(addr)
	t.Cleanup(func() { _ = cache.Close() })

	if err := cache.Set(ctx, "k", domain.SummaryReport{TotalSpent: 1}, time.Minute); err != nil {
		t.Fatal(err)
	}
	if err := container.Terminate(ctx); err != nil {
		t.Fatal(err)
	}

	start := time.Now()
	_, _, err := cache.Get(ctx, "k")
	elapsed := time.Since(start)
	if err == nil {
		t.Fatal("expected error after redis stop")
	}
	if elapsed > time.Second {
		t.Fatalf("stopped redis blocked for %s", elapsed)
	}
	if cache.Metrics().ReadErrors == 0 {
		t.Fatal("expected read_errors after redis stop")
	}

	start = time.Now()
	_, err = cache.Version(ctx, "u1")
	if err == nil {
		t.Fatal("expected version lookup to fail while cache is cooling down")
	}
	if time.Since(start) > 200*time.Millisecond {
		t.Fatalf("cooldown path blocked for %s", time.Since(start))
	}
}

func TestRedisCache_PausedRedisTimesOut(t *testing.T) {
	requireDocker(t)
	ctx := context.Background()
	addr, terminate := startRedis(t, ctx)
	defer terminate()

	cache := newTestCache(addr)
	t.Cleanup(func() { _ = cache.Close() })

	admin := goredis.NewClient(&goredis.Options{
		Addr:         addr,
		DialTimeout:  time.Second,
		ReadTimeout:  time.Second,
		WriteTimeout: time.Second,
		MaxRetries:   -1,
	})
	t.Cleanup(func() { _ = admin.Close() })

	if err := admin.Do(ctx, "CLIENT", "PAUSE", 3000, "ALL").Err(); err != nil {
		t.Fatalf("CLIENT PAUSE: %v", err)
	}

	start := time.Now()
	_, _, err := cache.Get(ctx, "k")
	elapsed := time.Since(start)
	if err == nil {
		t.Fatal("expected timeout while redis is paused")
	}
	if elapsed > time.Second {
		t.Fatalf("paused redis blocked for %s", elapsed)
	}
	if cache.Metrics().ReadErrors == 0 {
		t.Fatal("expected read_errors while redis is paused")
	}
}

func TestRedisCache_FailedInvalidationDoesNotServeStaleKey(t *testing.T) {
	requireDocker(t)
	ctx := context.Background()
	addr, terminate := startRedis(t, ctx)
	defer terminate()

	cache := newTestCache(addr)
	t.Cleanup(func() { _ = cache.Close() })

	version, err := cache.Version(ctx, "u1")
	if err != nil {
		t.Fatal(err)
	}
	key := domain.ReportSummaryCacheKey("u1", version, "2024-05-01", "2024-05-31")
	if err := cache.Set(ctx, key, domain.SummaryReport{TotalSpent: 15}, time.Minute); err != nil {
		t.Fatal(err)
	}

	admin := goredis.NewClient(&goredis.Options{
		Addr:         addr,
		DialTimeout:  time.Second,
		ReadTimeout:  time.Second,
		WriteTimeout: time.Second,
		MaxRetries:   -1,
	})
	t.Cleanup(func() { _ = admin.Close() })
	if err := admin.Do(ctx, "CLIENT", "PAUSE", 1200, "ALL").Err(); err != nil {
		t.Fatalf("CLIENT PAUSE: %v", err)
	}
	if err := cache.InvalidateUser(ctx, "u1"); err == nil {
		t.Fatal("expected invalidation to fail while redis is paused")
	}

	time.Sleep(2500 * time.Millisecond)

	newVersion, err := cache.Version(ctx, "u1")
	if err != nil {
		t.Fatal(err)
	}
	if newVersion != version+1 {
		t.Fatalf("version=%d, want %d", newVersion, version+1)
	}
	newKey := domain.ReportSummaryCacheKey("u1", newVersion, "2024-05-01", "2024-05-31")
	_, hit, err := cache.Get(ctx, newKey)
	if err != nil {
		t.Fatal(err)
	}
	if hit {
		t.Fatal("expected miss for the new cache version after delayed invalidation")
	}
}

func TestRedisCache_CanceledRequestDoesNotOpenCooldown(t *testing.T) {
	requireDocker(t)
	ctx := context.Background()
	addr, terminate := startRedis(t, ctx)
	defer terminate()

	cache := newTestCache(addr)
	t.Cleanup(func() { _ = cache.Close() })

	canceled, cancel := context.WithCancel(ctx)
	cancel()
	if _, _, err := cache.Get(canceled, "k"); err == nil {
		t.Fatal("expected canceled get to fail")
	}

	if _, hit, err := cache.Get(ctx, "missing"); err != nil || hit {
		t.Fatalf("cache stayed unavailable after canceled request: hit=%v err=%v", hit, err)
	}
}

func TestNoopCache_AlwaysMisses(t *testing.T) {
	t.Parallel()

	cache := rediscache.NewNoop()
	_, hit, err := cache.Get(context.Background(), "k")
	if err != nil || hit {
		t.Fatalf("hit=%v err=%v", hit, err)
	}
	metrics := cache.Metrics()
	if metrics.Enabled || metrics.Misses != 1 {
		t.Fatalf("metrics=%+v", metrics)
	}
}

func newTestCache(addr string) *rediscache.ReportCache {
	return rediscache.New(rediscache.Options{
		Addr:         addr,
		DialTimeout:  200 * time.Millisecond,
		ReadTimeout:  150 * time.Millisecond,
		WriteTimeout: 150 * time.Millisecond,
		VersionTTL:   time.Hour,
	})
}

func adminTTL(t *testing.T, addr, key string) (time.Duration, error) {
	t.Helper()
	client := goredis.NewClient(&goredis.Options{
		Addr:         addr,
		DialTimeout:  time.Second,
		ReadTimeout:  time.Second,
		WriteTimeout: time.Second,
		MaxRetries:   -1,
	})
	t.Cleanup(func() { _ = client.Close() })
	return client.TTL(context.Background(), key).Result()
}

func startRedis(t *testing.T, ctx context.Context) (string, func()) {
	t.Helper()
	container, addr := startRedisContainer(t, ctx)
	return addr, func() {
		_ = container.Terminate(ctx)
	}
}

func startRedisContainer(t *testing.T, ctx context.Context) (*tcredis.RedisContainer, string) {
	t.Helper()
	var container *tcredis.RedisContainer
	var err error
	for attempt := 0; attempt < 5; attempt++ {
		container, err = tcredis.Run(ctx, "redis:7-alpine", testcontainers.WithWaitStrategy(
			wait.ForAll(
				wait.ForLog("* Ready to accept connections"),
				wait.ForListeningPort("6379/tcp"),
			).WithStartupTimeout(60*time.Second),
		))
		if err == nil {
			break
		}
		time.Sleep(time.Duration(attempt+1) * 400 * time.Millisecond)
	}
	if err != nil {
		t.Fatalf("start redis: %v", err)
	}
	conn, err := container.ConnectionString(ctx)
	if err != nil {
		_ = container.Terminate(ctx)
		t.Fatalf("redis connection string: %v", err)
	}
	parsed, err := url.Parse(conn)
	if err != nil {
		_ = container.Terminate(ctx)
		t.Fatalf("parse redis url: %v", err)
	}
	return container, parsed.Host
}

func requireDocker(t *testing.T) {
	t.Helper()
	if testing.Short() {
		t.Skip("skipping testcontainers in short mode")
	}
	if _, err := exec.LookPath("docker"); err != nil {
		t.Skip("docker is not installed")
	}
	cmd := exec.Command("docker", "info")
	if err := cmd.Run(); err != nil {
		t.Skip("docker daemon is not available")
	}
}
