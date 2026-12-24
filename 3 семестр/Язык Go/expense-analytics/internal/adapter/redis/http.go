package rediscache

import (
	"encoding/json"
	"net/http"
)

// MetricsProvider exposes cache counters.
type MetricsProvider interface {
	Metrics() Metrics
}

// Cache is a report cache that can be closed and queried for metrics.
type Cache interface {
	MetricsProvider
	Close() error
}

// MetricsHandler serves cache counters as JSON.
func MetricsHandler(provider MetricsProvider) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		_ = json.NewEncoder(w).Encode(provider.Metrics())
	})
}
