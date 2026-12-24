package budget

import (
	"context"
	"fmt"
	"log/slog"
	"strings"
	"time"

	"github.com/google/uuid"
	"github.com/mipt-masters/expense-analytics/internal/domain"
)

type Service struct {
	repo  domain.BudgetRepository
	cache domain.ReportCache
	ttl   time.Duration
	log   *slog.Logger
}

func NewService(repo domain.BudgetRepository, cache domain.ReportCache, ttl time.Duration, log *slog.Logger) *Service {
	if ttl <= 0 {
		ttl = 20 * time.Second
	}
	if log == nil {
		log = slog.Default()
	}
	return &Service{repo: repo, cache: cache, ttl: ttl, log: log}
}

func (s *Service) Upsert(ctx context.Context, in domain.UpsertBudgetInput) (domain.Budget, error) {
	if err := in.Validate(); err != nil {
		return domain.Budget{}, err
	}
	b := domain.Budget{
		ID:          uuid.NewString(),
		UserID:      strings.TrimSpace(in.UserID),
		Category:    domain.NormalizeCategory(in.Category),
		LimitAmount: in.LimitAmount,
		Period:      in.NormalizedPeriod(),
		UpdatedAt:   time.Now().UTC(),
	}
	saved, err := s.repo.Upsert(ctx, b)
	if err != nil {
		return domain.Budget{}, err
	}
	if s.cache != nil {
		if err := s.cache.InvalidateUser(ctx, saved.UserID); err != nil {
			s.log.Warn("cache invalidate failed", "err", err, "user_id", saved.UserID)
		}
	}
	return saved, nil
}

func (s *Service) List(ctx context.Context, userID string) ([]domain.Budget, error) {
	userID = strings.TrimSpace(userID)
	if userID == "" {
		return nil, fmt.Errorf("%w: user_id is required", domain.ErrValidation)
	}

	cacheKey, useCache := s.cacheKey(ctx, userID)
	if useCache {
		cached, ok, err := s.cache.GetBudgets(ctx, cacheKey)
		if err != nil {
			s.log.Warn("budget cache read failed", "err", err, "key", cacheKey)
		} else if ok {
			return cached, nil
		}
	}

	items, err := s.repo.List(ctx, userID)
	if err != nil {
		return nil, err
	}
	if useCache {
		if err := s.cache.SetBudgets(ctx, cacheKey, items, s.ttl); err != nil {
			s.log.Warn("failed to cache budgets", "err", err, "key", cacheKey)
		}
	}
	return items, nil
}

func (s *Service) cacheKey(ctx context.Context, userID string) (string, bool) {
	if s.cache == nil {
		return "", false
	}
	version, err := s.cache.Version(ctx, userID)
	if err != nil {
		s.log.Warn("cache version failed", "err", err, "user_id", userID)
		return "", false
	}
	return domain.BudgetsCacheKey(userID, version), true
}
