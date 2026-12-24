package transaction

import (
	"context"
	"fmt"
	"log/slog"
	"strings"
	"sync"
	"time"

	"github.com/google/uuid"
	"github.com/mipt-masters/expense-analytics/internal/domain"
)

type Service struct {
	txs   domain.TransactionRepository
	cache domain.ReportCache
	log   *slog.Logger
}

func NewService(
	txs domain.TransactionRepository,
	cache domain.ReportCache,
	log *slog.Logger,
) *Service {
	if log == nil {
		log = slog.Default()
	}
	return &Service{txs: txs, cache: cache, log: log}
}

func (s *Service) Create(ctx context.Context, in domain.NewTransactionInput) (domain.Transaction, error) {
	tx, err := s.CreateDeferred(ctx, in)
	if err != nil {
		return domain.Transaction{}, err
	}
	s.invalidateCache(ctx, tx.UserID)
	return tx, nil
}

// CreateDeferred stores a transaction and leaves cache invalidation to the caller.
func (s *Service) CreateDeferred(ctx context.Context, in domain.NewTransactionInput) (domain.Transaction, error) {
	if err := in.Validate(); err != nil {
		return domain.Transaction{}, err
	}

	now := time.Now().UTC()
	tx := domain.Transaction{
		ID:          uuid.NewString(),
		UserID:      strings.TrimSpace(in.UserID),
		Amount:      in.Amount,
		Category:    domain.NormalizeCategory(in.Category),
		Description: in.Description,
		Date:        in.Date.UTC().Truncate(24 * time.Hour),
		CreatedAt:   now,
	}
	if err := s.txs.Create(ctx, tx); err != nil {
		return domain.Transaction{}, err
	}
	return tx, nil
}

func (s *Service) List(ctx context.Context, userID string, from, to *time.Time) ([]domain.Transaction, error) {
	return s.ListPage(ctx, userID, from, to, domain.MaxTransactionList, 0)
}

func (s *Service) ListPage(ctx context.Context, userID string, from, to *time.Time, limit, offset int) ([]domain.Transaction, error) {
	userID = strings.TrimSpace(userID)
	if userID == "" {
		return nil, fmt.Errorf("%w: user_id is required", domain.ErrValidation)
	}
	return s.txs.List(ctx, userID, from, to, limit, offset)
}

// InvalidateCache drops cached reports and budget lists for the user.
func (s *Service) InvalidateCache(ctx context.Context, userID string) {
	s.invalidateCache(ctx, strings.TrimSpace(userID))
}

type BulkResult struct {
	Created int
	Failed  int
	Errors  []BulkError
}

type BulkError struct {
	Index   int
	Message string
}

// BulkCreate processes items concurrently with a worker pool. Safe under -race.
func (s *Service) BulkCreate(ctx context.Context, userID string, items []domain.NewTransactionInput, workers int) (BulkResult, error) {
	userID = strings.TrimSpace(userID)
	if userID == "" {
		return BulkResult{}, fmt.Errorf("%w: user_id is required", domain.ErrValidation)
	}
	if workers <= 0 {
		workers = 4
	}
	if workers > domain.MaxBulkWorkers {
		workers = domain.MaxBulkWorkers
	}
	if len(items) > domain.MaxBulkItems {
		return BulkResult{}, fmt.Errorf("%w: bulk items limit is %d", domain.ErrValidation, domain.MaxBulkItems)
	}

	type job struct {
		idx int
		in  domain.NewTransactionInput
	}
	type outcome struct {
		idx int
		err error
	}

	jobs := make(chan job)
	outcomes := make(chan outcome, len(items))

	var wg sync.WaitGroup
	for w := 0; w < workers; w++ {
		wg.Add(1)
		go func() {
			defer wg.Done()
			for j := range jobs {
				select {
				case <-ctx.Done():
					outcomes <- outcome{idx: j.idx, err: ctx.Err()}
					continue
				default:
				}
				j.in.UserID = userID
				_, err := s.CreateDeferred(ctx, j.in)
				outcomes <- outcome{idx: j.idx, err: err}
			}
		}()
	}

	go func() {
		defer close(jobs)
		for i, item := range items {
			select {
			case <-ctx.Done():
				for j := i; j < len(items); j++ {
					outcomes <- outcome{idx: j, err: ctx.Err()}
				}
				return
			case jobs <- job{idx: i, in: item}:
			}
		}
	}()

	go func() {
		wg.Wait()
		close(outcomes)
	}()

	result := BulkResult{}
	for out := range outcomes {
		if out.err != nil {
			result.Failed++
			result.Errors = append(result.Errors, BulkError{
				Index:   out.idx,
				Message: out.err.Error(),
			})
			continue
		}
		result.Created++
	}
	if result.Created > 0 {
		s.invalidateCache(ctx, userID)
	}

	if ctx.Err() != nil && result.Created == 0 && result.Failed == 0 {
		return result, ctx.Err()
	}
	return result, nil
}

func (s *Service) invalidateCache(ctx context.Context, userID string) {
	if s.cache == nil {
		return
	}
	if err := s.cache.InvalidateUser(ctx, userID); err != nil {
		s.log.Warn("cache invalidate failed", "err", err, "user_id", userID)
	}
}
