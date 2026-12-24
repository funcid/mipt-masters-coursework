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

	cfg := Config{
		AppEnv:          getEnv("APP_ENV", "development"),
		GatewayHTTPAddr: getEnv("GATEWAY_HTTP_ADDR", ":8080"),
		LedgerGRPCAddr:  getEnv("LEDGER_GRPC_ADDR", ":9091"),
		LedgerHTTPAddr:  getEnv("LEDGER_HTTP_ADDR", ":9101"),
		AuthGRPCAddr:    getEnv("AUTH_GRPC_ADDR", ":9092"),
		PostgresDSN: getEnv("POSTGRES_DSN",
			"postgres://expense:expense@localhost:5432/expense?sslmode=disable"),
		RedisAddr:         getEnv("REDIS_ADDR", "localhost:6379"),
		RedisDB:           getEnvInt("REDIS_DB", 0),
		RedisPassword:     os.Getenv("REDIS_PASSWORD"),
		RedisEnabled:      getEnvBool("REDIS_ENABLED", true),
		RedisDialTimeout:  getEnvDuration("REDIS_DIAL_TIMEOUT", 200*time.Millisecond),
		RedisReadTimeout:  getEnvDuration("REDIS_READ_TIMEOUT", 150*time.Millisecond),
		RedisWriteTimeout: getEnvDuration("REDIS_WRITE_TIMEOUT", 150*time.Millisecond),
		LedgerMetricsURL:  getEnv("LEDGER_METRICS_URL", "http://localhost:9101"),
		JWTSecret:         getEnv("JWT_SECRET", "dev-secret-change-me"),
		JWTExpiresIn:      getEnvDuration("JWT_EXPIRES_IN", 24*time.Hour),
		ReportCacheTTL:    getEnvDuration("REPORT_CACHE_TTL", 30*time.Second),
		BudgetCacheTTL:    getEnvDuration("BUDGET_CACHE_TTL", 20*time.Second),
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

func getEnvInt(key string, fallback int) int {
	v := os.Getenv(key)
	if v == "" {
		return fallback
	}
	n, err := strconv.Atoi(v)
	if err != nil {
		return fallback
	}
	return n
}

func getEnvBool(key string, fallback bool) bool {
	v := strings.TrimSpace(strings.ToLower(os.Getenv(key)))
	if v == "" {
		return fallback
	}
	switch v {
	case "1", "true", "yes", "on":
		return true
	case "0", "false", "no", "off":
		return false
	default:
		return fallback
	}
}

func getEnvDuration(key string, fallback time.Duration) time.Duration {
	v := os.Getenv(key)
	if v == "" {
		return fallback
	}
	d, err := time.ParseDuration(v)
	if err != nil {
		return fallback
	}
	return d
}
