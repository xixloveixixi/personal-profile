package main

import (
	"log"
	"os"

	"github.com/gin-contrib/cors"
	"github.com/gin-gonic/gin"

	"github.com/jiangyixi/personal-profile/backend/internal/config"
	"github.com/jiangyixi/personal-profile/backend/internal/db"
	"github.com/jiangyixi/personal-profile/backend/internal/router"
)

// main用于启动HTTP服务。
func main() {
	gormDB, err := db.New(config.DB)
	if err != nil {
		log.Fatalf("db init: %v", err)
	}

	r := gin.Default()
	if config.CORSEnabled {
		r.Use(cors.New(cors.Config{
			AllowOriginFunc:  config.IsAllowedCORSOrigin,
			AllowMethods:     []string{"GET", "POST", "PUT", "DELETE", "OPTIONS"},
			AllowHeaders:     []string{"Origin", "Content-Type", "Authorization"},
			AllowCredentials: true,
		}))
	}
	router.Setup(r, gormDB)

	addr := ":" + getEnv("PORT", "8080")
	log.Printf("server listening on %s", addr)
	if err := r.Run(addr); err != nil {
		log.Fatalf("server exited: %v", err)
	}
}

func getEnv(key, fallback string) string {
	if v := os.Getenv(key); v != "" {
		return v
	}
	return fallback
}
