package main

import (
	"context"
	"errors"
	"log"
	"os"
	"os/signal"
	"strconv"
	"syscall"
	"time"

	"github.com/jiangyixi/personal-profile/backend/internal/config"
	"github.com/jiangyixi/personal-profile/backend/internal/db"
	"github.com/jiangyixi/personal-profile/backend/internal/memoryworker"
	"github.com/jiangyixi/personal-profile/backend/internal/model"
	"github.com/jiangyixi/personal-profile/backend/internal/repository"
)

type repoStore struct {
	repo *repository.MemoryPersistenceRepo
}

func (s repoStore) ListReadyMemoryOutboxOwners(now time.Time) ([]uint64, error) {
	return s.repo.ListReadyMemoryOutboxOwners(now)
}

func (s repoStore) LeaseNextMemoryOutbox(ownerID uint64, now time.Time, leaseToken string, leaseDuration time.Duration) (*model.TransactionalOutbox, error) {
	item, err := s.repo.LeaseNextMemoryOutbox(ownerID, now, leaseToken, leaseDuration)
	if errors.Is(err, repository.ErrNotFound) {
		return nil, nil
	}
	return item, err
}

func (s repoStore) CompleteMemoryOutbox(ownerID, outboxID uint64, leaseToken string, now time.Time) error {
	return s.repo.CompleteMemoryOutbox(ownerID, outboxID, leaseToken, now)
}

func (s repoStore) FailMemoryOutbox(ownerID, outboxID uint64, leaseToken, errorType, errorMessage string, now time.Time) error {
	return s.repo.FailMemoryOutbox(ownerID, outboxID, leaseToken, errorType, errorMessage, now)
}

func main() {
	gormDB, err := db.New(config.DB)
	if err != nil {
		log.Fatalf("db init: %v", err)
	}
	repo := repository.NewMemoryPersistenceRepo(gormDB)
	indexAlias := getEnv("MEMORY_ELASTICSEARCH_INDEX_ALIAS", memoryworker.DefaultIndexAlias)
	sink, err := memoryworker.NewHTTPBulkSink(getEnv("MEMORY_ELASTICSEARCH_URL", "http://127.0.0.1:9200"), getEnv("MEMORY_ELASTICSEARCH_API_KEY", ""))
	if err != nil {
		log.Fatalf("Elasticsearch init: %v", err)
	}
	worker, err := memoryworker.New(memoryworker.Config{
		Store: repoStore{repo: repo}, EventSource: repo, Sink: sink, IndexAlias: indexAlias,
		PollInterval:  getDuration("MEMORY_OUTBOX_POLL_INTERVAL", memoryworker.DefaultPollInterval),
		LeaseDuration: getDuration("MEMORY_OUTBOX_LEASE_DURATION", memoryworker.DefaultLeaseDuration),
		MaxPerPoll:    getInt("MEMORY_OUTBOX_MAX_PER_POLL", memoryworker.DefaultMaxPerPoll),
	})
	if err != nil {
		log.Fatalf("worker init: %v", err)
	}
	ctx, stop := signal.NotifyContext(context.Background(), syscall.SIGINT, syscall.SIGTERM)
	defer stop()
	log.Printf("memory outbox worker listening on index %s", indexAlias)
	if err := worker.Run(ctx); err != nil && !errors.Is(err, context.Canceled) {
		log.Fatalf("worker exited: %v", err)
	}
}

func getEnv(key, fallback string) string {
	if value := os.Getenv(key); value != "" {
		return value
	}
	return fallback
}

func getDuration(key string, fallback time.Duration) time.Duration {
	value := os.Getenv(key)
	if value == "" {
		return fallback
	}
	parsed, err := time.ParseDuration(value)
	if err != nil || parsed <= 0 {
		return fallback
	}
	return parsed
}

func getInt(key string, fallback int) int {
	value := os.Getenv(key)
	if value == "" {
		return fallback
	}
	parsed, err := strconv.Atoi(value)
	if err != nil || parsed <= 0 {
		return fallback
	}
	return parsed
}
