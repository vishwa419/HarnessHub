export function sanitizeId(value) {
  return String(value).replace(/[^a-zA-Z0-9_]/g, "_");
}

export function toSystemMermaid(systemGraph) {
  const nodes = systemGraph?.nodes || [];
  const edges = systemGraph?.edges || [];
  const nodeLines = nodes.map((n) => {
    const id = sanitizeId(n.nodeId);
    const label = `${n.name || n.nodeId}`;
    return `${id}["${label}"]`;
  });
  const edgeLines = edges.map((e) => {
    const fromId = sanitizeId(e.from);
    const toId = sanitizeId(e.to);
    return `${fromId} --> ${toId}`;
  });
  return ["flowchart LR", ...nodeLines, ...edgeLines].join("\n");
}

export function toDagMermaid(taskDag, taskQueue) {
  const nodes = taskDag?.nodes || [];
  const edges = taskDag?.edges || [];
  const statusByTaskId = {};
  (taskQueue?.items || []).forEach((item) => {
    if (item?.taskId) {
      statusByTaskId[item.taskId] = item.status;
    }
  });
  const nodeLines = nodes.map((n) => {
    const id = sanitizeId(n.taskId);
    const liveStatus = statusByTaskId[n.taskId] || n.status || "Unknown";
    const label = `${n.title} (${liveStatus})`;
    return `${id}["${label}"]`;
  });
  const edgeLines = edges.map((e) => {
    const fromId = sanitizeId(e.fromTaskId);
    const toId = sanitizeId(e.toTaskId);
    return `${fromId} --> ${toId}`;
  });
  return ["flowchart LR", ...nodeLines, ...edgeLines].join("\n");
}

