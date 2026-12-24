package postgres_test

import (
	"context"
	"database/sql"
	"errors"
	"os/exec"
	"sync"
	"sync/atomic"
	"testing"
	"time"

	"github.com/google/uuid"
	"github.com/mipt-masters/expense-analytics/internal/adapter/postgres"
	"github.com/mipt-masters/expense-analytics/internal/domain"
	"github.com/testcontainers/testcontainers-go"
	tcpostgres "github.com/testcontainers/testcontainers-go/modules/postgres"
	"github.com/testcontainers/testcontainers-go/wait"
)

func TestCreate_ConcurrentBudgetLimit(t *testing.T) {
	db := startPostgres(t)
	ctx := context.Background()

	userID := uuid.NewString()
	users := postgres.NewUserRepo(db)
	if err := users.Create(ctx, domain.User{
		ID: userID, Email: userID + "@example.com", Name: "Test", PasswordHash: "hash", CreatedAt: time.Now().UTC(),
	}); err != nil {
		t.Fatal(err)
	}

	budgets := postgres.NewBudgetRepo(db)
	if _, err := budgets.Upsert(ctx, domain.Budget{
		ID: uuid.NewString(), UserID: userID, Category: "food", LimitAmount: 100, Period: "monthly", UpdatedAt: time.Now().UTC(),
	}); err != nil {
		t.Fatal(err)
	}

	txs := postgres.NewTransactionRepo(db)
	date := time.Date(2024, 5, 10, 0, 0, 0, 0, time.UTC)

	const workers = 20
	var created atomic.Int64
	var rejected atomic.Int64
	var wg sync.WaitGroup
	wg.Add(workers)
	for i := 0; i < workers; i++ {
		go func() {
			defer wg.Done()
			err := txs.Create(ctx, domain.Transaction{
				ID: uuid.NewString(), UserID: userID, Amount: 10, Category: "food",
				Date: date, CreatedAt: time.Now().UTC(),
			})
			if err == nil {
				created.Add(1)
				return
			}
			if errors.Is(err, domain.ErrBudgetExceeded) {
				rejected.Add(1)
				return
			}
			t.Errorf("unexpected error: %v", err)
		}()
	}
	wg.Wait()

	if created.Load() != 10 {
		t.Fatalf("created=%d, want 10", created.Load())
	}
	if rejected.Load() != 10 {
		t.Fatalf("rejected=%d, want 10", rejected.Load())
	}

	from, to := domain.MonthBounds(date)
	spent, err := txs.SumByCategory(ctx, userID, "food", from, to)
	if err != nil {
		t.Fatal(err)
	}
	if spent != 100 {
		t.Fatalf("spent=%.2f, want 100", spent)
	}

	var stored float64
	if err := db.QueryRowContext(ctx, `
		SELECT spent FROM category_month_spend
		WHERE user_id = $1 AND category = 'food' AND month = '2024-05-01'
	`, userID).Scan(&stored); err != nil {
		t.Fatal(err)
	}
	if stored != 100 {
		t.Fatalf("stored month spend=%.2f, want 100", stored)
	}
}

func TestCreate_UsesSpendAccumulatedBeforeBudget(t *testing.T) {
	db := startPostgres(t)
	ctx := context.Background()
	userID := uuid.NewString()
	users := postgres.NewUserRepo(db)
	if err := users.Create(ctx, domain.User{
		ID: userID, Email: userID + "@example.com", Name: "Test", PasswordHash: "hash", CreatedAt: time.Now().UTC(),
	}); err != nil {
		t.Fatal(err)
	}

	txs := postgres.NewTransactionRepo(db)
	date := time.Date(2024, 7, 10, 0, 0, 0, 0, time.UTC)
	if err := txs.Create(ctx, domain.Transaction{
		ID: uuid.NewString(), UserID: userID, Amount: 40, Category: "food",
		Date: date, CreatedAt: time.Now().UTC(),
	}); err != nil {
		t.Fatal(err)
	}

	budgets := postgres.NewBudgetRepo(db)
	if _, err := budgets.Upsert(ctx, domain.Budget{
		ID: uuid.NewString(), UserID: userID, Category: "food", LimitAmount: 50, Period: "monthly", UpdatedAt: time.Now().UTC(),
	}); err != nil {
		t.Fatal(err)
	}

	err := txs.Create(ctx, domain.Transaction{
		ID: uuid.NewString(), UserID: userID, Amount: 20, Category: "food",
		Date: date, CreatedAt: time.Now().UTC(),
	})
	if !errors.Is(err, domain.ErrBudgetExceeded) {
		t.Fatalf("got %v, want budget exceeded", err)
	}
}

func TestCreate_WaitsForConcurrentBudgetUpsert(t *testing.T) {
	db := startPostgres(t)
	ctx := context.Background()
	userID := uuid.NewString()
	users := postgres.NewUserRepo(db)
	if err := users.Create(ctx, domain.User{
		ID: userID, Email: userID + "@example.com", Name: "Test", PasswordHash: "hash", CreatedAt: time.Now().UTC(),
	}); err != nil {
		t.Fatal(err)
	}

	lockTx, err := db.BeginTx(ctx, nil)
	if err != nil {
		t.Fatal(err)
	}
	defer func() { _ = lockTx.Rollback() }()
	if _, err := lockTx.ExecContext(ctx, `SELECT pg_advisory_xact_lock(hashtext($1), hashtext($2))`, userID, "food"); err != nil {
		t.Fatal(err)
	}

	txs := postgres.NewTransactionRepo(db)
	done := make(chan error, 1)
	go func() {
		done <- txs.Create(ctx, domain.Transaction{
			ID: uuid.NewString(), UserID: userID, Amount: 80, Category: "food",
			Date: time.Date(2024, 6, 10, 0, 0, 0, 0, time.UTC), CreatedAt: time.Now().UTC(),
		})
	}()

	select {
	case err := <-done:
		t.Fatalf("create finished before budget lock was released: %v", err)
	case <-time.After(300 * time.Millisecond):
	}

	if _, err := lockTx.ExecContext(ctx, `
		INSERT INTO budgets (id, user_id, category, limit_amount, period, updated_at)
		VALUES ($1, $2, 'food', 50, 'monthly', NOW())
	`, uuid.NewString(), userID); err != nil {
		t.Fatal(err)
	}
	if err := lockTx.Commit(); err != nil {
		t.Fatal(err)
	}

	select {
	case err := <-done:
		if !errors.Is(err, domain.ErrBudgetExceeded) {
			t.Fatalf("got %v, want budget exceeded", err)
		}
	case <-time.After(3 * time.Second):
		t.Fatal("create did not finish after budget lock release")
	}
}

func startPostgres(t *testing.T) *sql.DB {
	t.Helper()
	requireDocker(t)
	ctx := context.Background()

	var container *tcpostgres.PostgresContainer
	var err error
	for attempt := 0; attempt < 5; attempt++ {
		container, err = tcpostgres.Run(ctx, "postgres:16-alpine",
			tcpostgres.WithDatabase("expense"),
			tcpostgres.WithUsername("expense"),
			tcpostgres.WithPassword("expense"),
			testcontainers.WithWaitStrategy(
				wait.ForLog("database system is ready to accept connections").WithOccurrence(2).WithStartupTimeout(60*time.Second),
			),
		)
		if err == nil {
			break
		}
		time.Sleep(time.Duration(attempt+1) * 400 * time.Millisecond)
	}
	if err != nil {
		t.Fatalf("start postgres: %v", err)
	}
	t.Cleanup(func() { _ = container.Terminate(ctx) })

	dsn, err := container.ConnectionString(ctx, "sslmode=disable")
	if err != nil {
		t.Fatal(err)
	}
	db, err := postgres.Open(ctx, dsn)
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { _ = db.Close() })
	if err := postgres.Migrate(db); err != nil {
		t.Fatal(err)
	}
	var statementTimeout, lockTimeout string
	if err := db.QueryRow(`SHOW statement_timeout`).Scan(&statementTimeout); err != nil {
		t.Fatal(err)
	}
	if err := db.QueryRow(`SHOW lock_timeout`).Scan(&lockTimeout); err != nil {
		t.Fatal(err)
	}
	if statementTimeout != "15s" || lockTimeout != "5s" {
		t.Fatalf("timeouts statement=%s lock=%s", statementTimeout, lockTimeout)
	}
	return db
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
