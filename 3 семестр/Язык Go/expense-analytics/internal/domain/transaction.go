package domain

import (
	"fmt"
	"strings"
	"time"
)

const (
	MaxTransactionList = 1000
	ExportPageSize     = 500
	MaxBulkItems       = 500
	MaxImportRows      = 2000
	MaxBulkWorkers     = 16
)

type Transaction struct {
	ID          string
	UserID      string
	Amount      float64
	Category    string
	Description string
	Date        time.Time
	CreatedAt   time.Time
}

type NewTransactionInput struct {
	UserID      string
	Amount      float64
	Category    string
	Description string
	Date        time.Time
}

// MonthBounds returns the inclusive UTC month range that contains d.
func MonthBounds(d time.Time) (time.Time, time.Time) {
	from, next := MonthDateRange(d)
	return from, next.Add(-time.Nanosecond)
}

// MonthDateRange returns the UTC month start and the exclusive next month start.
func MonthDateRange(d time.Time) (time.Time, time.Time) {
	d = d.UTC()
	from := time.Date(d.Year(), d.Month(), 1, 0, 0, 0, 0, time.UTC)
	return from, from.AddDate(0, 1, 0)
}

// NormalizeCategory trims category names so budget checks use a stable key.
func NormalizeCategory(category string) string {
	return strings.TrimSpace(category)
}

func (in NewTransactionInput) Validate() error {
	if strings.TrimSpace(in.UserID) == "" {
		return fmt.Errorf("%w: user_id is required", ErrValidation)
	}
	if in.Amount <= 0 {
		return fmt.Errorf("%w: amount must be > 0", ErrValidation)
	}
	if strings.TrimSpace(in.Category) == "" {
		return fmt.Errorf("%w: category is required", ErrValidation)
	}
	if in.Date.IsZero() {
		return fmt.Errorf("%w: date is required", ErrValidation)
	}
	return nil
}
