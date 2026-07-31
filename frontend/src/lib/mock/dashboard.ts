export type StatCard = {
  label: string;
  value: string;
  delta?: { value: string; direction: 'up' | 'down' };
  description: string;
  icon: 'nodes' | 'throughput' | 'latency';
};

export type ActivityRow = {
  timestamp: string;
  dataSource: string;
  entityObject: string;
  status: 'INDEXED' | 'QUEUED' | 'FAILED';
  payloadSize: string;
};

export type ProviderHealth = {
  name: string;
  vendor: string;
  latency: string;
  state: 'healthy' | 'warning' | 'slow';
};

export const stats: StatCard[] = [
  {
    label: 'Active nodes',
    value: '1,284',
    delta: { value: '12%', direction: 'up' },
    description: 'Nodes operational across 4 regions',
    icon: 'nodes'
  },
  {
    label: 'Token throughput',
    value: '8.4M',
    delta: { value: '/hr', direction: 'up' },
    description: 'Currently stable at baseline',
    icon: 'throughput'
  },
  {
    label: 'Avg latency',
    value: '42ms',
    delta: { value: '4ms', direction: 'down' },
    description: 'System wide p95 response',
    icon: 'latency'
  }
];

export const activity: ActivityRow[] = [
  {
    timestamp: '14:22:01.422',
    dataSource: 'S3_DOC_BUCKET',
    entityObject: 'annual_report_2023.pdf',
    status: 'INDEXED',
    payloadSize: '2.4 MB'
  },
  {
    timestamp: '14:21:58.109',
    dataSource: 'SLACK_WEBHOOK',
    entityObject: 'channel_general_logs',
    status: 'INDEXED',
    payloadSize: '12 KB'
  },
  {
    timestamp: '14:21:55.334',
    dataSource: 'DB_POSTGRES_PROD',
    entityObject: 'user_feedback_table',
    status: 'QUEUED',
    payloadSize: '1.1 GB'
  },
  {
    timestamp: '14:21:40.012',
    dataSource: 'NOTION_SYNC',
    entityObject: 'engineering_wiki_v4',
    status: 'FAILED',
    payloadSize: '45 KB'
  }
];

export const activityLegend = [
  { count: 12, state: 'INDEXED' as const },
  { count: 3, state: 'QUEUED' as const },
  { count: 1, state: 'FAILED' as const }
];

export const providers: ProviderHealth[] = [
  { name: 'GPT-4o', vendor: 'OpenAI', latency: '32ms', state: 'healthy' },
  { name: 'Gemini Pro', vendor: 'Google', latency: '48ms', state: 'healthy' },
  { name: 'Claude 3.5', vendor: 'Anthropic', latency: '124ms', state: 'slow' }
];

export const workspaceMeta = {
  environment: 'Production Environment',
  description:
    'Serving 14,202 concurrent users via customer-facing LLM interactions.',
  tags: ['v2.4.1-stable', 'US-EAST-1', 'PCI-DSS']
};
