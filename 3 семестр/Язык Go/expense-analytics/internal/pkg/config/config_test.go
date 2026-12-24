package config

import (
	"testing"
	"time"
)

func TestLoad_RejectsInvalidRedisSettings(t *testing.T) {
	t.Setenv("JWT_SECRET", "test-secret")
	t.Setenv("REDIS_ENABLED", "maybe")

	if _, err := Load(); err == nil {
		t.Fatal("expected invalid REDIS_ENABLED to fail")
	}

	t.Setenv("REDIS_ENABLED", "true")
	t.Setenv("REDIS_READ_TIMEOUT", "soon")
	if _, err := Load(); err == nil {
		t.Fatal("expected invalid REDIS_READ_TIMEOUT to fail")
	}
}

func TestLoad_DefaultsAndDisabledRedis(t *testing.T) {
	t.Setenv("JWT_SECRET", "test-secret")
	t.Setenv("REDIS_ENABLED", "false")
	t.Setenv("REDIS_DB", "0")
	t.Setenv("REDIS_DIAL_TIMEOUT", "200ms")
	t.Setenv("REDIS_READ_TIMEOUT", "150ms")
	t.Setenv("REDIS_WRITE_TIMEOUT", "150ms")
	t.Setenv("JWT_EXPIRES_IN", "24h")
	t.Setenv("REPORT_CACHE_TTL", "30s")
	t.Setenv("BUDGET_CACHE_TTL", "20s")

	cfg, err := Load()
	if err != nil {
		t.Fatal(err)
	}
	if cfg.RedisEnabled {
		t.Fatal("expected redis to be disabled")
	}
	if cfg.RedisReadTimeout != 150*time.Millisecond {
		t.Fatalf("read timeout=%s", cfg.RedisReadTimeout)
	}
}
