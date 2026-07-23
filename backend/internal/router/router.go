package router

import (
	"github.com/gin-gonic/gin"
	"gorm.io/gorm"

	"github.com/jiangyixi/personal-profile/backend/internal/handler"
	"github.com/jiangyixi/personal-profile/backend/internal/middleware"
	"github.com/jiangyixi/personal-profile/backend/internal/repository"
)

// Setup 注册所有路由。db 为 nil 时跳过依赖 DB 的路由组（仅用于早期阶段调试）。
func Setup(r *gin.Engine, db *gorm.DB) {
	api := r.Group("/api")

	// 公开接口（无 DB 时使用简化版健康检查）
	if db == nil {
		api.GET("/health", handler.Health)
		return
	}

	// 健康检查（带日志记录）
	healthLogRepo := repository.NewHealthCheckLogRepo(db)
	healthHandler := handler.NewHealthHandler(healthLogRepo)
	api.GET("/health", healthHandler.Check)

	// Stage 3 认证（DB 校验）
	userRepo := repository.NewSysUserRepo(db)
	authHandler := handler.NewAuthHandler(userRepo)
	api.POST("/auth/login", authHandler.Login)

	// 受保护接口（需登录）
	private := api.Group("")
	private.Use(middleware.Auth())
	private.GET("/auth/me", authHandler.Me)

	// Stage 2 业务路由

	// -- public_profile --
	profileRepo := repository.NewPublicProfileRepo(db)
	profileHandler := handler.NewProfileHandler(profileRepo)

	// -- public_contact --
	contactRepo := repository.NewPublicContactRepo(db)
	contactHandler := handler.NewContactHandler(contactRepo)

	// -- public_skill --
	skillRepo := repository.NewPublicSkillRepo(db)
	skillHandler := handler.NewSkillHandler(skillRepo)

	// -- site_config --
	siteConfigRepo := repository.NewSiteConfigRepo(db)
	siteConfigHandler := handler.NewSiteConfigHandler(siteConfigRepo)

	// -- portfolio_project --
	projectRepo := repository.NewPortfolioProjectRepo(db)
	projectHandler := handler.NewProjectHandler(projectRepo)

	// -- about_timeline --
	timelineRepo := repository.NewAboutTimelineRepo(db)
	timelineHandler := handler.NewAboutTimelineHandler(timelineRepo)

	public := api.Group("/public")
	public.GET("/profile", profileHandler.GetPublic)
	public.GET("/contacts", contactHandler.GetPublicContacts)
	public.GET("/skills", skillHandler.GetPublicSkills)
	public.GET("/site-config", siteConfigHandler.GetPublicSiteConfig)
	public.GET("/projects", projectHandler.GetPublicProjects)
	public.GET("/projects/:slug", projectHandler.GetProjectBySlug)
	public.GET("/about/timeline", timelineHandler.GetPublicTimeline)

	admin := api.Group("/admin")
	admin.Use(middleware.Auth(), middleware.RequireOwnerRole())
	admin.GET("/profile", profileHandler.GetAdmin)
	admin.PUT("/profile", profileHandler.Put)
	admin.GET("/contacts", contactHandler.GetAdminContacts)
	admin.POST("/contacts", contactHandler.CreateContact)
	admin.PUT("/contacts/:id", contactHandler.UpdateContact)
	admin.DELETE("/contacts/:id", contactHandler.DeleteContact)
	admin.GET("/skills", skillHandler.GetAdminSkills)
	admin.POST("/skills", skillHandler.CreateSkill)
	admin.PUT("/skills/:id", skillHandler.UpdateSkill)
	admin.DELETE("/skills/:id", skillHandler.DeleteSkill)
	admin.GET("/site-config", siteConfigHandler.GetAdminSiteConfig)
	admin.PUT("/site-config/:key", siteConfigHandler.UpsertSiteConfig)
	admin.GET("/projects", projectHandler.GetAdminProjects)
	admin.POST("/projects", projectHandler.CreateProject)
	admin.PUT("/projects/:id", projectHandler.UpdateProject)
	admin.DELETE("/projects/:id", projectHandler.DeleteProject)
	admin.GET("/about/timeline", timelineHandler.GetAdminTimeline)
	admin.POST("/about/timeline", timelineHandler.CreateTimeline)
	admin.PUT("/about/timeline/:id", timelineHandler.UpdateTimeline)
	admin.DELETE("/about/timeline/:id", timelineHandler.DeleteTimeline)

	// 健康检查统计
	healthStatsHandler := handler.NewHealthStatsHandler(healthLogRepo)
	admin.GET("/health-stats", healthStatsHandler.GetStats)

	// Stage 7 私有学习工作台
	learningProfileRepo := repository.NewLearningProfileRepo(db)
	learningProfileHandler := handler.NewLearningProfileHandler(learningProfileRepo)
	learningGoalRepo := repository.NewLearningGoalRepo(db)
	learningGoalHandler := handler.NewLearningGoalHandler(learningGoalRepo)

	// Stage 8 学习计划
	learningPlanRepo := repository.NewLearningPlanRepo(db)
	learningTaskRepo := repository.NewLearningTaskRepo(db)
	learningProgressRepo := repository.NewLearningProgressRepo(db)
	learningPlanHandler := handler.NewLearningPlanHandler(
		learningPlanRepo, learningTaskRepo, learningProgressRepo, learningGoalRepo, learningProfileRepo,
	)

	// Stage 9 Agent 对话
	agentConversationRepo := repository.NewAgentConversationRepo(db)
	agentMessageRepo := repository.NewAgentMessageRepo(db)
	agentConversationHandler := handler.NewAgentConversationHandler(agentConversationRepo, agentMessageRepo)

	// Stage 12 知识图谱
	knowledgeNodeRepo := repository.NewKnowledgeNodeRepo(db)
	knowledgeEdgeRepo := repository.NewKnowledgeEdgeRepo(db)
	knowledgeBootstrapRepo := repository.NewKnowledgeBootstrapRepo(db)
	knowledgeSuggestionRepo := repository.NewKnowledgeSuggestionRepo(db)
	knowledgeSyncRepo := repository.NewKnowledgeSyncRepo(db)
	knowledgeGraphHandler := handler.NewKnowledgeGraphHandler(
		knowledgeNodeRepo,
		knowledgeEdgeRepo,
		learningGoalRepo,
		knowledgeBootstrapRepo,
		knowledgeSuggestionRepo,
		knowledgeSyncRepo,
	)

	// Stage 13 面试复盘草稿与材料解析
	resumeRepo := repository.NewResumeDocumentRepo(db)
	resumeHandler := handler.NewResumeHandler(resumeRepo)
	interviewReviewRepo := repository.NewInterviewReviewRepo(db)
	interviewReviewQuestionRepo := repository.NewInterviewReviewQuestionRepo(db)
	interviewReviewActionRepo := repository.NewInterviewReviewActionRepo(db)
	interviewReviewRunRepo := repository.NewInterviewReviewRunRepo(db)
	interviewReviewHandler := handler.NewInterviewReviewHandler(interviewReviewRepo, interviewReviewQuestionRepo, interviewReviewActionRepo, interviewReviewRunRepo)
	memoryRepo := repository.NewMemoryPersistenceRepo(db)
	memoryHandler := handler.NewMemoryHandler(memoryRepo)
	memoryRetrieveHandler, err := handler.NewMemoryRetrieveHandler(memoryRepo)
	if err != nil {
		panic(err)
	}

	privateGroup := api.Group("/private")
	privateGroup.Use(middleware.Auth(), middleware.RequireOwnerRole())
	privateGroup.GET("/learning/profile", learningProfileHandler.GetLearningProfile)
	privateGroup.PUT("/learning/profile", learningProfileHandler.UpsertLearningProfile)
	privateGroup.GET("/learning/resume", resumeHandler.Get)
	privateGroup.PUT("/learning/resume", resumeHandler.Put)
	privateGroup.GET("/learning/goals", learningGoalHandler.GetLearningGoals)
	privateGroup.POST("/learning/goals", learningGoalHandler.CreateLearningGoal)
	privateGroup.PUT("/learning/goals/:id", learningGoalHandler.UpdateLearningGoal)
	privateGroup.DELETE("/learning/goals/:id", learningGoalHandler.DeleteLearningGoal)

	// FB-6 学习计划路由
	privateGroup.GET("/learning/plans", learningPlanHandler.GetPlans)
	privateGroup.POST("/learning/plans", learningPlanHandler.CreatePlan)
	privateGroup.PUT("/learning/plans/:id", learningPlanHandler.UpdatePlan)
	privateGroup.DELETE("/learning/plans/:id", learningPlanHandler.DeletePlan)
	privateGroup.POST("/learning/plans/generate", handler.ProxyGeneratePlan)
	privateGroup.GET("/learning/plans/:planId/tasks", learningPlanHandler.GetTasks)
	privateGroup.POST("/learning/plans/:planId/tasks", learningPlanHandler.CreateTask)
	privateGroup.PUT("/learning/tasks/:id", learningPlanHandler.UpdateTask)
	privateGroup.DELETE("/learning/tasks/:id", learningPlanHandler.DeleteTask)
	privateGroup.GET("/learning/tasks/:taskId/progress", learningPlanHandler.GetProgress)
	privateGroup.POST("/learning/tasks/:taskId/progress", learningPlanHandler.CreateProgress)

	privateGroup.GET("/agent/conversations", agentConversationHandler.GetConversations)
	privateGroup.GET("/agent/conversations/:id/history", agentConversationHandler.ProxyConversationHistory)
	privateGroup.DELETE("/agent/conversations/:id", agentConversationHandler.DeleteConversation)

	privateGroup.GET("/learning/knowledge/nodes", knowledgeGraphHandler.GetNodes)
	privateGroup.POST("/learning/knowledge/nodes", knowledgeGraphHandler.CreateNode)
	privateGroup.PUT("/learning/knowledge/nodes/:id", knowledgeGraphHandler.UpdateNode)
	privateGroup.DELETE("/learning/knowledge/nodes/:id", knowledgeGraphHandler.DeleteNode)
	privateGroup.GET("/learning/knowledge/edges", knowledgeGraphHandler.GetEdges)
	privateGroup.POST("/learning/knowledge/edges", knowledgeGraphHandler.CreateEdge)
	privateGroup.PUT("/learning/knowledge/edges/:id", knowledgeGraphHandler.UpdateEdge)
	privateGroup.DELETE("/learning/knowledge/edges/:id", knowledgeGraphHandler.DeleteEdge)
	privateGroup.POST("/learning/knowledge/initialize", knowledgeGraphHandler.Initialize)
	privateGroup.GET("/learning/knowledge/integrity", knowledgeGraphHandler.GetIntegrity)
	privateGroup.POST("/learning/knowledge/sync", knowledgeGraphHandler.SyncKnowledge)
	privateGroup.GET("/learning/knowledge/summary", knowledgeGraphHandler.GetSummary)
	privateGroup.GET("/learning/knowledge/goals/:goalId/graph", knowledgeGraphHandler.GetGoalGraph)
	privateGroup.GET("/learning/knowledge/goals/:goalId/next-path", knowledgeGraphHandler.GetGoalNextPath)
	privateGroup.GET("/learning/knowledge/suggestions", knowledgeGraphHandler.GetSuggestions)
	privateGroup.POST("/learning/knowledge/suggestions", knowledgeGraphHandler.CreateSuggestion)
	privateGroup.POST("/learning/knowledge/suggestions/:id/accept", knowledgeGraphHandler.AcceptSuggestion)
	privateGroup.POST("/learning/knowledge/suggestions/:id/reject", knowledgeGraphHandler.RejectSuggestion)

	privateGroup.GET("/learning/interview-reviews", interviewReviewHandler.List)
	privateGroup.POST("/learning/interview-reviews", interviewReviewHandler.Create)
	privateGroup.POST("/learning/interview-reviews/batch-delete", interviewReviewHandler.BatchDelete)
	privateGroup.GET("/learning/interview-reviews/:id", interviewReviewHandler.Get)
	privateGroup.GET("/learning/interview-reviews/:id/runs/:runId", interviewReviewHandler.GetRunTrace)
	privateGroup.DELETE("/learning/interview-reviews/:id", interviewReviewHandler.Delete)
	privateGroup.POST("/learning/interview-reviews/:id/materials/parse", interviewReviewHandler.ParseMaterials)
	privateGroup.PUT("/learning/interview-reviews/:id/draft", interviewReviewHandler.SaveDraft)
	privateGroup.POST("/learning/interview-reviews/:id/analyze", interviewReviewHandler.Analyze)
	privateGroup.POST("/learning/interview-reviews/:id/retry", interviewReviewHandler.Retry)
	privateGroup.POST("/learning/interview-reviews/:id/actions/:actionId/accept", interviewReviewHandler.AcceptAction)
	privateGroup.POST("/learning/interview-reviews/:id/actions/:actionId/reject", interviewReviewHandler.RejectAction)
	privateGroup.POST("/learning/interview-reviews/:id/questions/:questionId/reference-answer", interviewReviewHandler.ReferenceAnswer)
	privateGroup.GET("/learning/memory/profile", memoryHandler.GetProfile)
	privateGroup.GET("/learning/memory/events", memoryHandler.ListEvents)
	privateGroup.GET("/learning/memory/corrections", memoryHandler.ListCorrections)
	privateGroup.POST("/learning/memory/corrections", memoryHandler.CreateCorrection)
	privateGroup.GET("/learning/memory/outbox", memoryHandler.ListOutbox)

	internalGroup := api.Group("/internal")
	internalGroup.Use(middleware.InternalServiceToken())
	internalGroup.POST("/learning/memory/retrieve", memoryRetrieveHandler.Retrieve)
}
