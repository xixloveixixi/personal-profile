FROM docker.elastic.co/elasticsearch/elasticsearch:8.15.3

ARG IK_VERSION=8.15.3

# The mapping contract requires IK. Build failures must remain visible instead
# of silently starting an ES node with a different analyzer.
RUN bin/elasticsearch-plugin install --batch \
  "https://release.infinilabs.com/analysis-ik/${IK_VERSION}/elasticsearch-analysis-ik-${IK_VERSION}.zip"
