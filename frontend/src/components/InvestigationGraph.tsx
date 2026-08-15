import {
  Background,
  Controls,
  Handle,
  MiniMap,
  Position,
  ReactFlow,
  type Edge,
  type Node,
  type NodeProps
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { Descriptions, Empty, List, Space, Tag, Typography } from "antd";
import { useMemo, useState } from "react";
import type {
  LoadedScenarioGraphEdge,
  LoadedScenarioGraphNode
} from "../api/client";
import { useI18n } from "../i18n/I18nContext";

interface InvestigationGraphProps {
  nodes: LoadedScenarioGraphNode[];
  edges: LoadedScenarioGraphEdge[];
  onEdgeTraceability?: (edgeId: string) => void;
}

interface GraphNodeData extends Record<string, unknown> {
  label: string;
  nodeType: string;
  status: string;
  evidenceIds: string[];
}

type TraceNode = Node<GraphNodeData, "traceusbNode">;

const nodeTypeColor: Record<string, string> = {
  ClueNode: "blue",
  AssetNode: "green",
  EvidenceNode: "purple",
  TaskNode: "orange",
  HypothesisNode: "gold",
  QuestionNode: "red",
  ProcessNode: "magenta"
};

const nodeTypeBackground: Record<string, string> = {
  ClueNode: "#eff6ff",
  AssetNode: "#ecfdf3",
  EvidenceNode: "#f5f3ff",
  TaskNode: "#fff7ed",
  HypothesisNode: "#fefce8",
  QuestionNode: "#fff1f2",
  ProcessNode: "#fdf2f8"
};

function TraceGraphNode({ data }: NodeProps<TraceNode>) {
  const accentColor = nodeTypeColor[data.nodeType] ?? "default";
  const backgroundColor = nodeTypeBackground[data.nodeType] ?? "#ffffff";

  return (
    <div className="trace-graph-node" style={{ backgroundColor }}>
      <Handle type="target" position={Position.Left} />
      <Space direction="vertical" size={6} className="full-width">
        <Typography.Text strong className="trace-graph-node-label">
          {data.label}
        </Typography.Text>
        <Space size={6} wrap>
          <Tag color={accentColor}>{data.nodeType}</Tag>
          <Tag>{data.status}</Tag>
        </Space>
        {data.evidenceIds.length > 0 && (
          <Typography.Text className="trace-graph-evidence">
            {data.evidenceIds.join(", ")}
          </Typography.Text>
        )}
      </Space>
      <Handle type="source" position={Position.Right} />
    </div>
  );
}

const nodeTypes = {
  traceusbNode: TraceGraphNode
};

function buildFlowNodes(nodes: LoadedScenarioGraphNode[]): TraceNode[] {
  return nodes.map((node, index) => ({
    id: node.node_id,
    type: "traceusbNode",
    position: {
      x: index * 300,
      y: index % 2 === 0 ? 30 : 190
    },
    data: {
      label: node.label,
      nodeType: node.node_type,
      status: node.status,
      evidenceIds: node.properties.evidence_ids ?? []
    }
  }));
}

function buildFlowEdges(edges: LoadedScenarioGraphEdge[]): Edge[] {
  return edges.map((edge) => {
    const isCorrelationEdge = edge.edge_id.startsWith("EDGE-CORR-");
    return {
      id: edge.edge_id,
      source: edge.source_node_id,
      target: edge.target_node_id,
      type: "smoothstep",
      animated:
        isCorrelationEdge ||
        edge.edge_type.includes("nat") ||
        edge.edge_type.includes("maps"),
      label: edge.edge_type,
      data: {
        evidenceId: edge.evidence_id,
        traceable: isCorrelationEdge
      },
      style: {
        stroke: isCorrelationEdge ? "#1677ff" : "#1f6feb",
        strokeWidth: isCorrelationEdge ? 3 : 2,
        cursor: "pointer"
      },
      labelStyle: {
        fill: "#344054",
        fontSize: 12,
        fontWeight: 600
      },
      labelBgStyle: {
        fill: "#ffffff",
        fillOpacity: 0.92
      }
    };
  });
}

function InvestigationGraph({ nodes, edges, onEdgeTraceability }: InvestigationGraphProps) {
  const { t } = useI18n();
  const [selectedNodeId, setSelectedNodeId] = useState<string | null>(
    nodes[0]?.node_id ?? null
  );

  const flowNodes = useMemo(() => buildFlowNodes(nodes), [nodes]);
  const flowEdges = useMemo(() => buildFlowEdges(edges), [edges]);
  const selectedNode =
    nodes.find((node) => node.node_id === selectedNodeId) ?? nodes[0] ?? null;
  const selectedNodeEdges = selectedNode
    ? edges.filter(
        (edge) =>
          edge.source_node_id === selectedNode.node_id ||
          edge.target_node_id === selectedNode.node_id
      )
    : [];

  if (nodes.length === 0) {
    return <Empty description={t("graph.nodeEmpty")} />;
  }

  return (
    <div className="investigation-graph-shell">
      <div className="investigation-graph-canvas">
        <ReactFlow
          nodes={flowNodes}
          edges={flowEdges}
          nodeTypes={nodeTypes}
          fitView
          fitViewOptions={{ padding: 0.18 }}
          minZoom={0.25}
          maxZoom={1.6}
          onNodeClick={(_, node) => setSelectedNodeId(node.id)}
          onEdgeClick={(_, edge) => onEdgeTraceability?.(edge.id)}
          nodesDraggable
          nodesConnectable={false}
          elementsSelectable
        >
          <Background gap={22} color="#d0d5dd" />
          <MiniMap
            pannable
            zoomable
            nodeColor={(node) => {
              const nodeType =
                typeof node.data?.nodeType === "string"
                  ? node.data.nodeType
                  : "";
              return nodeTypeBackground[nodeType] ?? "#ffffff";
            }}
          />
          <Controls showInteractive={false} />
        </ReactFlow>
      </div>

      <div className="investigation-graph-detail">
        {selectedNode ? (
          <Space direction="vertical" size={12} className="full-width">
            <div>
              <Typography.Title level={5}>
                {selectedNode.label}
              </Typography.Title>
              <Space wrap>
                <Tag color={nodeTypeColor[selectedNode.node_type] ?? "default"}>
                  {selectedNode.node_type}
                </Tag>
                <Tag>{selectedNode.status}</Tag>
              </Space>
            </div>
            <Descriptions column={1} size="small" className="path-table">
              <Descriptions.Item label="Node ID">
                <Typography.Text copyable className="path-text">
                  {selectedNode.node_id}
                </Typography.Text>
              </Descriptions.Item>
              <Descriptions.Item label="Evidence ID">
                <Space wrap>
                  {(selectedNode.properties.evidence_ids ?? []).map(
                    (evidenceId) => (
                      <Tag key={evidenceId} color="blue">
                        {evidenceId}
                      </Tag>
                    )
                  )}
                </Space>
              </Descriptions.Item>
            </Descriptions>
            <div>
              <Typography.Text strong>{t("graph.relatedEdges")}</Typography.Text>
              <List
                size="small"
                dataSource={selectedNodeEdges}
                locale={{ emptyText: t("graph.relatedEdgesEmpty") }}
                renderItem={(edge) => (
                  <List.Item>
                    <Space direction="vertical" size={4} className="full-width">
                      <Typography.Text>{edge.edge_type}</Typography.Text>
                      <Space wrap>
                        <Tag>{edge.source_node_id}</Tag>
                        <Tag>{edge.target_node_id}</Tag>
                        <Tag color="blue">{edge.evidence_id}</Tag>
                      </Space>
                    </Space>
                  </List.Item>
                )}
              />
            </div>
          </Space>
        ) : (
          <Empty description={t("graph.selectNode")} />
        )}
      </div>
    </div>
  );
}

export default InvestigationGraph;
