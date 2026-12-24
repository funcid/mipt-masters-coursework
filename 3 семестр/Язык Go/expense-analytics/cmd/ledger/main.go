package main

import (
	"context"
	"log/slog"
	"net"
	"net/http"
	"os"
	"os/signal"
	"syscall"
	"time"

	ledgerv1 "github.com/mipt-masters/expense-analytics/api/gen/ledger/v1"
	ledgergrpc "github.com/mipt-masters/expense-analytics/internal/adapter/grpc/ledger"
	"github.com/mipt-masters/expense-analytics/internal/adapter/postgres"
	rediscache "github.com/mipt-masters/expense-analytics/internal/adapter/redis"
	"github.com/mipt-masters/expense-analytics/internal/domain"
	"github.com/mipt-masters/expense-analytics/internal/pkg/config"
	budgetuc "github.com/mipt-masters/expense-analytics/internal/usecase/budget"
	"github.com/mipt-masters/expense-analytics/internal/usecase/csvio"
	reportuc "github.com/mipt-masters/expense-analytics/internal/usecase/report"
	txuc "github.com/mipt-masters/expense-analytics/internal/usecase/transaction"
	"google.golang.org/grpc"
	"google.golang.org/grpc/reflection"
)

type cacheHandle interface {
	domain.ReportCache
	rediscache.MetricsProvider
	Close() error
}

func main() {
	log := slog.New(slog.NewJSONHandler(os.Stdout, &slog.HandlerOptions{Level: slog.LevelInfo}))
	cfg, err := config.Load(".env")
	if err != nil {
		log.Error("config", "err", err)
		os.Exit(1)
	}

	ctx, stop := signal.NotifyContext(context.Background(), syscall.SIGINT, syscall.SIGTERM)
	defer stop()

	db, err := postgres.Open(ctx, cfg.PostgresDSN)
	if err != nil {
		log.Error("postgres", "err", err)
		os.Exit(1)
	}
	defer db.Close()

	cache := openCache(cfg, log)
	defer cache.Close()

	txRepo := postgres.NewTransactionRepo(db)
	budgetRepo := postgres.NewBudgetRepo(db)
	txSvc := txuc.NewService(txRepo, cache, log)
	budgetSvc := budgetuc.NewService(budgetRepo, cache, cfg.BudgetCacheTTL, log)
	reportSvc := reportuc.NewService(txRepo, budgetRepo, cache, cfg.ReportCacheTTL, log)
	csvSvc := csvio.NewService(txSvc)

	metricsMux := http.NewServeMux()
	metricsMux.Handle("/metrics", rediscache.MetricsHandler(cache))
	metricsServer := &http.Server{
		Addr:              cfg.LedgerHTTPAddr,
		Handler:           metricsMux,
		ReadHeaderTimeout: 5 * time.Second,
	}
	go func() {
		log.Info("ledger metrics HTTP started", "addr", cfg.LedgerHTTPAddr)
		if err := metricsServer.ListenAndServe(); err != nil && err != http.ErrServerClosed {
			log.Error("metrics serve", "err", err)
			stop()
		}
	}()

	lis, err := net.Listen("tcp", cfg.LedgerGRPCAddr)
	if err != nil {
		log.Error("listen", "err", err)
		os.Exit(1)
	}

	server := grpc.NewServer()
	ledgerv1.RegisterLedgerServiceServer(server, ledgergrpc.NewServer(txSvc, budgetSvc, reportSvc, csvSvc))
	reflection.Register(server)

	go func() {
		log.Info("ledger gRPC started", "addr", cfg.LedgerGRPCAddr)
		if err := server.Serve(lis); err != nil {
			log.Error("serve", "err", err)
			stop()
		}
	}()

	<-ctx.Done()
	log.Info("shutting down ledger")
	shutdownCtx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
	defer cancel()
	_ = metricsServer.Shutdown(shutdownCtx)
	stopped := make(chan struct{})
	go func() {
		server.GracefulStop()
		close(stopped)
	}()
	select {
	case <-stopped:
	case <-time.After(5 * time.Second):
		server.Stop()
	}
}

func openCache(cfg config.Config, log *slog.Logger) cacheHandle {
	if !cfg.RedisEnabled {
		log.Info("redis cache disabled")
		return rediscache.NewNoop()
	}
	versionTTL := cfg.ReportCacheTTL
	if cfg.BudgetCacheTTL > versionTTL {
		versionTTL = cfg.BudgetCacheTTL
	}
	cache := rediscache.New(rediscache.Options{
		Addr:         cfg.RedisAddr,
		DB:           cfg.RedisDB,
		Password:     cfg.RedisPassword,
		DialTimeout:  cfg.RedisDialTimeout,
		ReadTimeout:  cfg.RedisReadTimeout,
		WriteTimeout: cfg.RedisWriteTimeout,
		VersionTTL:   versionTTL + time.Hour,
		Log:          log,
	})
	log.Info("redis cache configured (lazy connect)", "addr", cfg.RedisAddr, "db", cfg.RedisDB)
	return cache
}
