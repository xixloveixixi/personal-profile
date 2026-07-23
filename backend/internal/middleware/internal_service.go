package middleware

import (
	"net/http"

	"github.com/gin-gonic/gin"

	"github.com/jiangyixi/personal-profile/backend/internal/config"
	"github.com/jiangyixi/personal-profile/backend/internal/response"
)

// InternalServiceToken protects backend endpoints called by the Agent service.
func InternalServiceToken() gin.HandlerFunc {
	return func(c *gin.Context) {
		if c.GetHeader("X-Internal-Service-Token") != config.AgentServiceInternalToken {
			response.Abort(c, http.StatusUnauthorized, 40100, "内部服务令牌无效")
			return
		}
		c.Next()
	}
}
