package domain

import (
	"context"
	"strconv"
	"time"
)

type TransactionRepository interface {
	Create(ctx context.Context, tx Transaction) error
	List(ctx context.Context, userID string, from, to *time.Time, limit, offset int) ([]Transaction, error)
	SumByCategory(ctx context.Context, userID, category string, from, to time.Time) (float64, error)
	SumAllByCategory(ctx context.Context, userID string, from, to time.Time) (map[string]float64, error)
}

type BudgetRepository interface {
	Upsert(ctx context.Context, budget Budget) (Budget, error)
	List(ctx context.Context, userID string) ([]Budget, error)
	GetByCategory(ctx context.Context, userID, category string) (*Budget, error)
}

type UserRepository interface {
	Create(ctx context.Context, user User) error
	GetByEmail(ctx context.Context, email string) (*User, error)
	GetByID(ctx context.Context, id string) (*User, error)
}

type ReportCache interface {
	Version(ctx context.Context, userID string) (int64, error)
	Get(ctx context.Context, key string) (*SummaryReport, bool, error)
	Set(ctx context.Context, key string, report SummaryReport, ttl time.Duration) error
	GetBudgets(ctx context.Context, key string) ([]Budget, bool, error)
	SetBudgets(ctx context.Context, key string, budgets []Budget, ttl time.Duration) error
	Del(ctx context.Context, keys ...string) error
	InvalidateUser(ctx context.Context, userID string) error
}

func ReportSummaryCacheKey(userID string, version int64, from, to string) string {
	return "report:summary:" + userID + ":" + strconv.FormatInt(version, 10) + ":" + from + ":" + to
}

func BudgetsCacheKey(userID string, version int64) string {
	return "budgets:all:" + userID + ":" + strconv.FormatInt(version, 10)
}

func CacheVersionKey(userID string) string {
	return "cache:ver:" + userID
}

type TokenService interface {
	Issue(userID, email string) (token string, expiresIn int64, err error)
	Parse(token string) (userID, email string, err error)
}

type PasswordHasher interface {
	Hash(password string) (string, error)
	Compare(hash, password string) error
}
