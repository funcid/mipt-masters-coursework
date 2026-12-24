package transaction_test

import (
	"context"
	"errors"
	"fmt"
	"sync"
	"sync/atomic"
	"testing"
	"time"

	"github.com/mipt-masters/expense-analytics/internal/domain"
	"github.com/mipt-masters/expense-analytics/internal/usecase/transaction"
)

type memTxRepo struct {
	mu      sync.Mutex
	items   []domain.Transaction
	budgets map[string]domain.Budget
}

func (m *memTxRepo) Create(_ context.Context, tx domain.Transaction) error {
	m.mu.Lock()
	defer m.mu.Unlock()
	if budget, ok := m.budgets[tx.UserID+":"+tx.Category]; ok {
		from, to := domain.MonthBounds(tx.Date)
		var spent float64
		for _, item := range m.items {
			if item.UserID == tx.UserID && item.Category == tx.Category && !item.Date.Before(from) && !item.Date.After(to) {
				spent += item.Amount
			}
		}
		if err := domain.CheckBudgetExceeded(spent, tx.Amount, budget.LimitAmount); err != nil {
			return fmt.Errorf(
				"%w: category=%s spent=%.2f + amount=%.2f > limit=%.2f",
				err, tx.Category, spent, tx.Amount, budget.LimitAmount,
			)
		}
	}
	m.items = append(m.items, tx)
	return nil
}

func (m *memTxRepo) List(_ context.Context, userID string, from, to *time.Time) ([]domain.Transaction, error) {
	m.mu.Lock()
	defer m.mu.Unlock()
	out := make([]domain.Transaction, 0)
	for _, item := range m.items {
		if item.UserID != userID {
			continue
		}
		if from != nil && item.Date.Before(*from) {
			continue
		}
		if to != nil && item.Date.After(*to) {
			continue
		}
		out = append(out, item)
	}
	return out, nil
}

func (m *memTxRepo) SumByCategory(_ context.Context, userID, category string, from, to time.Time) (float64, error) {
	m.mu.Lock()
	defer m.mu.Unlock()
	var sum float64
	for _, item := range m.items {
		if item.UserID == userID && item.Category == category && !item.Date.Before(from) && !item.Date.After(to) {
			sum += item.Amount
		}
	}
	return sum, nil
}

func (m *memTxRepo) SumAllByCategory(_ context.Context, userID string, from, to time.Time) (map[string]float64, error) {
	m.mu.Lock()
	defer m.mu.Unlock()
	out := map[string]float64{}
	for _, item := range m.items {
		if item.UserID == userID && !item.Date.Before(from) && !item.Date.After(to) {
			out[item.Category] += item.Amount
		}
	}
	return out, nil
}

func (m *memTxRepo) stored() []domain.Transaction {
	m.mu.Lock()
	defer m.mu.Unlock()
	out := make([]domain.Transaction, len(m.items))
	copy(out, m.items)
	return out
}

type noopCache struct{}

func (noopCache) Version(context.Context, string) (int64, error) { return 0, nil }
func (noopCache) Get(context.Context, string) (*domain.SummaryReport, bool, error) {
	return nil, false, nil
}
func (noopCache) Set(context.Context, string, domain.SummaryReport, time.Duration) error { return nil }
func (noopCache) GetBudgets(context.Context, string) ([]domain.Budget, bool, error) {
	return nil, false, nil
}
func (noopCache) SetBudgets(context.Context, string, []domain.Budget, time.Duration) error {
	return nil
}
func (noopCache) Del(context.Context, ...string) error         { return nil }
func (noopCache) InvalidateUser(context.Context, string) error { return nil }

func TestCreate_RejectsWhenBudgetExceeded(t *testing.T) {
	t.Parallel()

	txs := &memTxRepo{budgets: map[string]domain.Budget{
		"u1:food": {UserID: "u1", Category: "food", LimitAmount: 100},
	}}
	svc := transaction.NewService(txs, noopCache{}, nil)

	date := time.Date(2024, 3, 10, 0, 0, 0, 0, time.UTC)
	_, err := svc.Create(context.Background(), domain.NewTransactionInput{
		UserID: "u1", Amount: 60, Category: "food", Date: date,
	})
	if err != nil {
		t.Fatalf("first create: %v", err)
	}

	_, err = svc.Create(context.Background(), domain.NewTransactionInput{
		UserID: "u1", Amount: 50, Category: " food ", Date: date,
	})
	if !errors.Is(err, domain.ErrBudgetExceeded) {
		t.Fatalf("got %v, want budget exceeded", err)
	}
	if len(txs.stored()) != 1 {
		t.Fatalf("expected 1 stored transaction, got %d", len(txs.stored()))
	}
}

func TestBulkCreate_RaceSafe(t *testing.T) {
	t.Parallel()

	txs := &memTxRepo{budgets: map[string]domain.Budget{}}
	svc := transaction.NewService(txs, noopCache{}, nil)

	date := time.Date(2024, 4, 1, 0, 0, 0, 0, time.UTC)
	items := make([]domain.NewTransactionInput, 50)
	for i := range items {
		items[i] = domain.NewTransactionInput{
			Amount: float64(i + 1), Category: "misc", Date: date,
		}
	}

	result, err := svc.BulkCreate(context.Background(), "u1", items, 8)
	if err != nil {
		t.Fatal(err)
	}
	if result.Created != 50 || result.Failed != 0 {
		t.Fatalf("created=%d failed=%d", result.Created, result.Failed)
	}
}

func TestCreate_ConcurrentBudgetLimit(t *testing.T) {
	t.Parallel()

	txs := &memTxRepo{budgets: map[string]domain.Budget{
		"u1:food": {UserID: "u1", Category: "food", LimitAmount: 100},
	}}
	svc := transaction.NewService(txs, noopCache{}, nil)
	date := time.Date(2024, 5, 1, 0, 0, 0, 0, time.UTC)

	const workers = 20
	var created atomic.Int64
	var rejected atomic.Int64
	var wg sync.WaitGroup
	wg.Add(workers)
	for i := 0; i < workers; i++ {
		go func() {
			defer wg.Done()
			_, err := svc.Create(context.Background(), domain.NewTransactionInput{
				UserID: "u1", Amount: 10, Category: "food", Date: date,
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

	var spent float64
	for _, item := range txs.stored() {
		spent += item.Amount
	}
	if spent != 100 {
		t.Fatalf("spent=%.2f, want 100", spent)
	}
}

func TestBulkCreate_DoesNotExceedBudget(t *testing.T) {
	t.Parallel()

	txs := &memTxRepo{budgets: map[string]domain.Budget{
		"u1:food": {UserID: "u1", Category: "food", LimitAmount: 50},
	}}
	svc := transaction.NewService(txs, noopCache{}, nil)
	date := time.Date(2024, 5, 2, 0, 0, 0, 0, time.UTC)

	items := make([]domain.NewTransactionInput, 10)
	for i := range items {
		items[i] = domain.NewTransactionInput{Amount: 10, Category: "food", Date: date}
	}
	result, err := svc.BulkCreate(context.Background(), "u1", items, 8)
	if err != nil {
		t.Fatal(err)
	}
	if result.Created != 5 || result.Failed != 5 {
		t.Fatalf("created=%d failed=%d, want 5/5", result.Created, result.Failed)
	}
}
