package config

import (
	"fmt"
	"os"
	"strconv"
	"strings"
	"time"

	"github.com/joho/godotenv"
)

type Config struct {
	AppEnv string

	GatewayHTTPAddr string
	LedgerGRPCAddr  string
	LedgerHTTPAddr  string
	AuthGRPCAddr    string

	PostgresDSN   string
	RedisAddr     string
	RedisDB       int
	RedisPassword string
	RedisEnabled  bool

	RedisDialTimeout  time.Duration
	RedisReadTimeout  time.Duration
	RedisWriteTimeout time.Duration

	LedgerMetricsURL string

	JWTSecret      string
	JWTExpiresIn   time.Duration
	ReportCacheTTL time.Duration
	BudgetCacheTTL time.Duration
}

func Load(envFiles ...string) (Config, error) {
	for _, f := range envFiles {
		_ = godotenv.Load(f)
	}

	redisDB, err := getEnvInt("REDIS_DB", 0)
	if err != nil {
		return Config{}, err
	}
	redisEnabled, err := getEnvBool("REDIS_ENABLED", true)
	if err != nil {
		return Config{}, err
	}
	redisDial, err := getEnvDuration("REDIS_DIAL_TIMEOUT", 200*time.Millisecond)
	if err != nil {
		return Config{}, err
	}
	redisRead, err := getEnvDuration("REDIS_READ_TIMEOUT", 150*time.Millisecond)
	if err != nil {
		return Config{}, err
	}
	redisWrite, err := getEnvDuration("REDIS_WRITE_TIMEOUT", 150*time.Millisecond)
	if err != nil {
		return Config{}, err
	}
	jwtExpires, err := getEnvDuration("JWT_EXPIRES_IN", 24*time.Hour)
	if err != nil {
		return Config{}, err
	}
	reportTTL, err := getEnvDuration("REPORT_CACHE_TTL", 30*time.Second)
	if err != nil {
		return Config{}, err
	}
	budgetTTL, err := getEnvDuration("BUDGET_CACHE_TTL", 20*time.Second)
	if err != nil {
		return Config{}, err
	}

	cfg := Config{
		AppEnv:          getEnv("APP_ENV", "development"),
		GatewayHTTPAddr: getEnv("GATEWAY_HTTP_ADDR", ":8080"),
		LedgerGRPCAddr:  getEnv("LEDGER_GRPC_ADDR", ":9091"),
		LedgerHTTPAddr:  getEnv("LEDGER_HTTP_ADDR", ":9101"),
		AuthGRPCAddr:    getEnv("AUTH_GRPC_ADDR", ":9092"),
		PostgresDSN: getEnv("POSTGRES_DSN",
			"postgres://expense:expense@localhost:5432/expense?sslmode=disable"),
		RedisAddr:         getEnv("REDIS_ADDR", "localhost:6379"),
		RedisDB:           redisDB,
		RedisPassword:     os.Getenv("REDIS_PASSWORD"),
		RedisEnabled:      redisEnabled,
		RedisDialTimeout:  redisDial,
		RedisReadTimeout:  redisRead,
		RedisWriteTimeout: redisWrite,
		LedgerMetricsURL:  getEnv("LEDGER_METRICS_URL", "http://localhost:9101"),
		JWTSecret:         getEnv("JWT_SECRET", "dev-secret-change-me"),
		JWTExpiresIn:      jwtExpires,
		ReportCacheTTL:    reportTTL,
		BudgetCacheTTL:    budgetTTL,
	}

	if cfg.RedisDB < 0 {
		return Config{}, fmt.Errorf("REDIS_DB must be >= 0")
	}
	for _, item := range []struct {
		name  string
		value time.Duration
	}{
		{"REDIS_DIAL_TIMEOUT", cfg.RedisDialTimeout},
		{"REDIS_READ_TIMEOUT", cfg.RedisReadTimeout},
		{"REDIS_WRITE_TIMEOUT", cfg.RedisWriteTimeout},
		{"JWT_EXPIRES_IN", cfg.JWTExpiresIn},
		{"REPORT_CACHE_TTL", cfg.ReportCacheTTL},
		{"BUDGET_CACHE_TTL", cfg.BudgetCacheTTL},
	} {
		if item.value <= 0 {
			return Config{}, fmt.Errorf("%s must be > 0", item.name)
		}
	}

	if !cfg.RedisEnabled || strings.TrimSpace(cfg.RedisAddr) == "" {
		cfg.RedisEnabled = false
	}

	if cfg.JWTSecret == "" || cfg.JWTSecret == "change-me" {
		return Config{}, fmt.Errorf("JWT_SECRET must be set")
	}
	return cfg, nil
}

func getEnv(key, fallback string) string {
	if v := os.Getenv(key); v != "" {
		return v
	}
	return fallback
}

func getEnvInt(key string, fallback int) (int, error) {
	v := os.Getenv(key)
	if v == "" {
		return fallback, nil
	}
	n, err := strconv.Atoi(v)
	if err != nil {
		return 0, fmt.Errorf("%s: %w", key, err)
	}
	return n, nil
}

func getEnvBool(key string, fallback bool) (bool, error) {
	v := strings.TrimSpace(strings.ToLower(os.Getenv(key)))
	if v == "" {
		return fallback, nil
	}
	switch v {
	case "1", "true", "yes", "on":
		return true, nil
	case "0", "false", "no", "off":
		return false, nil
	default:
		return false, fmt.Errorf("%s: invalid boolean %q", key, v)
	}
}

func getEnvDuration(key string, fallback time.Duration) (time.Duration, error) {
	v := os.Getenv(key)
	if v == "" {
		return fallback, nil
	}
	d, err := time.ParseDuration(v)
	if err != nil {
		return 0, fmt.Errorf("%s: %w", key, err)
	}
	return d, nil
}
