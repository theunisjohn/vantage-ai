import adminIcon from '$lib/assets/navitems/admin.png';
import agentSkillsIcon from '$lib/assets/navitems/builder.png';
import knowledgeIcon from '$lib/assets/navitems/knowledge.png';
import llmIcon from '$lib/assets/navitems/llm.png';
import optimizerIcon from '$lib/assets/navitems/experiments.png';
import playgroundIcon from '$lib/assets/navitems/playground.png';

export const adminJourneySteps = [
  {
    index: '01',
    title: 'Blank system detection',
    description: 'The product checks whether a root admin exists and whether completion and embedding providers are configured.'
  },
  {
    index: '02',
    title: 'Create admin login',
    description: 'A first-run admin setup screen establishes the root user for the platform.'
  },
  {
    index: '03',
    title: 'Configure completion provider',
    description: 'The administrator sets up a primary completion LLM using the provider catalogue and branded iconography.'
  },
  {
    index: '04',
    title: 'Configure embedding provider',
    description: 'A second pass captures the embedding stack so ingestion can proceed without backend validation failures.'
  },
  {
    index: '05',
    title: 'Admin login',
    description: 'The admin signs in through the regular authentication flow and lands in the main operating shell.'
  },
  {
    index: '06',
    title: 'Admin Dashboard',
    description: 'The dashboard exposes system stats first, with knowledge, experiments, builder, playground, and admin surfaces in the left rail.'
  }
];

export const dashboardMenu = [
  {
    label: 'Knowledge',
    icon: knowledgeIcon,
    items: ['Data Connectors', 'Data Sources', 'Pipelines']
  },
  {
    label: 'Experiments',
    icon: optimizerIcon,
    items: ['Evaluations', 'Deployments']
  },
  {
    label: 'Builder',
    icon: agentSkillsIcon,
    items: ['Agent Skills', 'Workspaces']
  },
  {
    label: 'Playground',
    icon: playgroundIcon,
    items: ['Workspaces']
  },
  {
    label: 'Admin',
    icon: adminIcon,
    items: ['Users', 'Groups']
  }
];

export const configuredProviders = [
  { name: 'Azure OpenAI Primary', kind: 'completion', model: 'gpt-4.1', status: 'Connected' },
  { name: 'OpenAI Embeddings', kind: 'embedding', model: 'text-embedding-3-large', status: 'Connected' },
  { name: 'Anthropic Sandbox', kind: 'completion', model: 'claude-sonnet', status: 'Optional' }
];
