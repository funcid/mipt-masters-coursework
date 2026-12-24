package postgres

import (
	"context"
	"database/sql"
	"errors"
	"fmt"
	"time"

	"github.com/mipt-masters/expense-analytics/internal/domain"
)

type TransactionRepo struct {
	db *sql.DB
}

func NewTransactionRepo(db *sql.DB) *TransactionRepo {
	return &TransactionRepo{db: db}
}

func (r *TransactionRepo) Create(ctx context.Context, tx domain.Transaction) (err error) {
	sqlTx, err := r.db.BeginTx(ctx, nil)
	if err != nil {
		return err
	}
	defer func() {
		if err != nil {
			_ = sqlTx.Rollback()
		}
	}()

	if _, err = sqlTx.ExecContext(ctx, `SELECT pg_advisory_xact_lock(hashtext($1), hashtext($2))`, tx.UserID, tx.Category); err != nil {
		return err
	}

	var limit sql.NullFloat64
	scanErr := sqlTx.QueryRowContext(ctx, `
		SELECT limit_amount
		FROM budgets
		WHERE user_id = $1 AND category = $2
		FOR UPDATE
	`, tx.UserID, tx.Category).Scan(&limit)
	if scanErr != nil && !errors.Is(scanErr, sql.ErrNoRows) {
		return scanErr
	}

	month, _ := domain.MonthDateRange(tx.Date)
	if _, err = sqlTx.ExecContext(ctx, `
		INSERT INTO category_month_spend (user_id, category, month, spent)
		VALUES ($1, $2, $3, 0)
		ON CONFLICT (user_id, category, month) DO NOTHING
	`, tx.UserID, tx.Category, month); err != nil {
		return err
	}

	var spent float64
	if err = sqlTx.QueryRowContext(ctx, `
		SELECT spent
		FROM category_month_spend
		WHERE user_id = $1 AND category = $2 AND month = $3
		FOR UPDATE
	`, tx.UserID, tx.Category, month).Scan(&spent); err != nil {
		return err
	}
	if scanErr == nil && limit.Valid {
		if checkErr := domain.CheckBudgetExceeded(spent, tx.Amount, limit.Float64); checkErr != nil {
			return fmt.Errorf(
				"%w: category=%s spent=%.2f + amount=%.2f > limit=%.2f",
				checkErr, tx.Category, spent, tx.Amount, limit.Float64,
			)
		}
	}

	if _, err = sqlTx.ExecContext(ctx, `
		INSERT INTO transactions (id, user_id, amount, category, description, date, created_at)
		VALUES ($1, $2, $3, $4, $5, $6, $7)
	`, tx.ID, tx.UserID, tx.Amount, tx.Category, tx.Description, tx.Date, tx.CreatedAt); err != nil {
		return err
	}
	if _, err = sqlTx.ExecContext(ctx, `
		UPDATE category_month_spend
		SET spent = spent + $4
		WHERE user_id = $1 AND category = $2 AND month = $3
	`, tx.UserID, tx.Category, month, tx.Amount); err != nil {
		return err
	}
	return sqlTx.Commit()
}

func (r *TransactionRepo) List(ctx context.Context, userID string, from, to *time.Time, limit, offset int) ([]domain.Transaction, error) {
	if limit <= 0 {
		limit = domain.MaxTransactionList
	}
	if offset < 0 {
		offset = 0
	}
	query := `
		SELECT id, user_id, amount, category, description, date, created_at
		FROM transactions
		WHERE user_id = $1
	`
	args := []any{userID}
	argN := 2
	if from != nil {
		query += ` AND date >= $` + itoa(argN)
		args = append(args, *from)
		argN++
	}
	if to != nil {
		query += ` AND date <= $` + itoa(argN)
		args = append(args, *to)
		argN++
	}
	query += ` ORDER BY date DESC, created_at DESC LIMIT $` + itoa(argN) + ` OFFSET $` + itoa(argN+1)
	args = append(args, limit, offset)

	rows, err := r.db.QueryContext(ctx, query, args...)
	if err != nil {
		return nil, err
	}
	defer rows.Close()

	out := make([]domain.Transaction, 0)
	for rows.Next() {
		var item domain.Transaction
		if err := rows.Scan(
			&item.ID, &item.UserID, &item.Amount, &item.Category,
			&item.Description, &item.Date, &item.CreatedAt,
		); err != nil {
			return nil, err
		}
		out = append(out, item)
	}
	return out, rows.Err()
}

func (r *TransactionRepo) SumByCategory(ctx context.Context, userID, category string, from, to time.Time) (float64, error) {
	var sum sql.NullFloat64
	err := r.db.QueryRowContext(ctx, `
		SELECT COALESCE(SUM(amount), 0)
		FROM transactions
		WHERE user_id = $1 AND category = $2 AND date >= $3 AND date <= $4
	`, userID, category, from, to).Scan(&sum)
	if err != nil {
		return 0, err
	}
	return sum.Float64, nil
}

func (r *TransactionRepo) SumAllByCategory(ctx context.Context, userID string, from, to time.Time) (map[string]float64, error) {
	rows, err := r.db.QueryContext(ctx, `
		SELECT category, COALESCE(SUM(amount), 0)
		FROM transactions
		WHERE user_id = $1 AND date >= $2 AND date <= $3
		GROUP BY category
	`, userID, from, to)
	if err != nil {
		return nil, err
	}
	defer rows.Close()

	out := make(map[string]float64)
	for rows.Next() {
		var cat string
		var sum float64
		if err := rows.Scan(&cat, &sum); err != nil {
			return nil, err
		}
		out[cat] = sum
	}
	return out, rows.Err()
}

func itoa(n int) string {
	if n < 10 {
		return string(rune('0' + n))
	}
	return fmtInt(n)
}

func fmtInt(n int) string {
	if n == 0 {
		return "0"
	}
	var b [12]byte
	i := len(b)
	for n > 0 {
		i--
		b[i] = byte('0' + n%10)
		n /= 10
	}
	return string(b[i:])
}
