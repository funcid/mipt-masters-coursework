package report

import (
	"context"
	"fmt"
	"log/slog"
	"sort"
	"strings"
	"time"

	"github.com/mipt-masters/expense-analytics/internal/domain"
)

type Service struct {
	txs     domain.TransactionRepository
	budgets domain.BudgetRepository
	cache   domain.ReportCache
	ttl     time.Duration
	log     *slog.Logger
}

func NewService(
	txs domain.TransactionRepository,
	budgets domain.BudgetRepository,
	cache domain.ReportCache,
	ttl time.Duration,
	log *slog.Logger,
) *Service {
	if ttl <= 0 {
		ttl = 30 * time.Second
	}
	if log == nil {
		log = slog.Default()
	}
	return &Service{txs: txs, budgets: budgets, cache: cache, ttl: ttl, log: log}
}

func (s *Service) Summary(ctx context.Context, userID string, from, to time.Time) (domain.SummaryReport, error) {
	userID = strings.TrimSpace(userID)
	if userID == "" {
		return domain.SummaryReport{}, fmt.Errorf("%w: user_id is required", domain.ErrValidation)
	}
	if from.IsZero() || to.IsZero() {
		return domain.SummaryReport{}, fmt.Errorf("%w: from and to are required", domain.ErrValidation)
	}
	if to.Before(from) {
		return domain.SummaryReport{}, fmt.Errorf("%w: to must be >= from", domain.ErrValidation)
	}

	from = from.UTC().Truncate(24 * time.Hour)
	to = to.UTC().Truncate(24 * time.Hour)

	cacheKey, useCache := s.cacheKey(ctx, userID, from, to)
	if useCache {
		cached, ok, err := s.cache.Get(ctx, cacheKey)
		if err != nil {
			s.log.Warn("report cache read failed", "err", err, "key", cacheKey)
		} else if ok && cached != nil {
			s.log.Info("report cache hit", "key", cacheKey)
			cached.CacheHit = true
			return *cached, nil
		} else {
			s.log.Info("report cache miss", "key", cacheKey)
		}
	}

	spentByCat, err := s.txs.SumAllByCategory(ctx, userID, from, to)
	if err != nil {
		return domain.SummaryReport{}, err
	}
	budgets, err := s.budgets.List(ctx, userID)
	if err != nil {
		return domain.SummaryReport{}, err
	}
	budgetMap := make(map[string]float64, len(budgets))
	for _, b := range budgets {
		budgetMap[b.Category] = b.LimitAmount
	}

	cats := make([]string, 0, len(spentByCat))
	for cat := range spentByCat {
		cats = append(cats, cat)
	}
	sort.Strings(cats)

	report := domain.SummaryReport{
		From:       from,
		To:         to,
		Categories: make([]domain.CategorySpend, 0, len(cats)),
		CacheHit:   false,
	}
	for _, cat := range cats {
		spent := spentByCat[cat]
		report.TotalSpent += spent
		report.Categories = append(report.Categories, domain.BuildCategorySpend(cat, spent, budgetMap[cat]))
	}

	if useCache {
		if err := s.cache.Set(ctx, cacheKey, report, s.ttl); err != nil {
			s.log.Warn("failed to cache report", "err", err)
		}
	}
	return report, nil
}

func (s *Service) cacheKey(ctx context.Context, userID string, from, to time.Time) (string, bool) {
	if s.cache == nil {
		return "", false
	}
	version, err := s.cache.Version(ctx, userID)
	if err != nil {
		s.log.Warn("cache version failed", "err", err, "user_id", userID)
		return "", false
	}
	return domain.ReportSummaryCacheKey(userID, version, from.Format("2006-01-02"), to.Format("2006-01-02")), true
}
