package rediscache

import "sync/atomic"

// Metrics is a snapshot of cache counters exposed by the ledger HTTP endpoint.
type Metrics struct {
	Hits             uint64 `json:"hit"`
	Misses           uint64 `json:"miss"`
	ReadErrors       uint64 `json:"read_errors"`
	WriteErrors      uint64 `json:"write_errors"`
	InvalidateErrors uint64 `json:"invalidate_errors"`
	Enabled          bool   `json:"enabled"`
}

type counters struct {
	hits             atomic.Uint64
	misses           atomic.Uint64
	readErrors       atomic.Uint64
	writeErrors      atomic.Uint64
	invalidateErrors atomic.Uint64
}

func (c *counters) snapshot(enabled bool) Metrics {
	return Metrics{
		Hits:             c.hits.Load(),
		Misses:           c.misses.Load(),
		ReadErrors:       c.readErrors.Load(),
		WriteErrors:      c.writeErrors.Load(),
		InvalidateErrors: c.invalidateErrors.Load(),
		Enabled:          enabled,
	}
}
