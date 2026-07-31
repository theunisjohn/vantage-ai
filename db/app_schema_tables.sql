
CREATE TABLE app.data_connector (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    name character varying(255) NOT NULL,
    vendor character varying(32) NOT NULL,
    identifier character varying(32) NOT NULL,
    config json
);


--
-- Name: data_source; Type: TABLE; Schema: app; Owner: -
--

CREATE TABLE app.data_source (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    name character varying(255) NOT NULL,
    data_connector_id uuid NOT NULL,
    config json
);


--
-- Name: embedding_provider; Type: TABLE; Schema: app; Owner: -
--

CREATE TABLE app.embedding_provider (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    name character varying(255) NOT NULL,
    provider character varying(32) NOT NULL,
    is_activated boolean DEFAULT false NOT NULL,
    llm_type character varying(32) DEFAULT 'embedding'::character varying NOT NULL,
    is_default boolean DEFAULT false NOT NULL,
    config json,
    is_fixed boolean DEFAULT false NOT NULL
);


--
-- Name: experiment; Type: TABLE; Schema: app; Owner: -
--

CREATE TABLE app.experiment (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    workspace_id uuid NOT NULL,
    name character varying(255) NOT NULL,
    description text,
    status character varying(32) DEFAULT 'draft'::character varying NOT NULL,
    baseline_config json,
    judge_provider_id uuid,
    mlflow_experiment_id character varying(64),
    champion_trial_id uuid,
    created_by uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now(),
    pre_actualize_snapshot json
);


--
-- Name: experiment_question; Type: TABLE; Schema: app; Owner: -
--

CREATE TABLE app.experiment_question (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    experiment_id uuid NOT NULL,
    question text NOT NULL,
    reference_answer text,
    ord integer DEFAULT 0 NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: experiment_trial; Type: TABLE; Schema: app; Owner: -
--

CREATE TABLE app.experiment_trial (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    experiment_id uuid NOT NULL,
    name character varying(255) NOT NULL,
    is_baseline boolean DEFAULT false NOT NULL,
    workspace_config_snapshot json NOT NULL,
    ingestion_overrides json,
    scratch_collections json,
    status character varying(32) DEFAULT 'pending'::character varying NOT NULL,
    mlflow_run_id character varying(64),
    avg_faithfulness double precision,
    avg_relevance double precision,
    avg_correctness double precision,
    composite_score double precision,
    avg_tokens_in double precision,
    avg_tokens_out double precision,
    avg_elapsed_ms double precision,
    avg_tool_calls double precision,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now(),
    avg_iterations double precision,
    efficiency_score double precision,
    avg_tool_selection double precision,
    avg_tool_arguments double precision,
    avg_tool_efficiency double precision,
    trajectory_score double precision
);


--
-- Name: experiment_trial_result; Type: TABLE; Schema: app; Owner: -
--

CREATE TABLE app.experiment_trial_result (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    trial_id uuid NOT NULL,
    question_id uuid NOT NULL,
    answer text DEFAULT ''::text NOT NULL,
    enhanced_query text,
    faithfulness double precision,
    relevance double precision,
    correctness double precision,
    judge_rationale text,
    judge_raw json,
    tokens_in integer DEFAULT 0 NOT NULL,
    tokens_out integer DEFAULT 0 NOT NULL,
    elapsed_ms integer,
    tool_calls json,
    retrieval_hits integer DEFAULT 0 NOT NULL,
    thread_stats_id uuid,
    mlflow_run_id character varying(64),
    error text,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    iterations integer DEFAULT 0 NOT NULL,
    tool_selection double precision,
    tool_arguments double precision,
    tool_efficiency double precision,
    trajectory_rationale text
);


--
-- Name: group; Type: TABLE; Schema: app; Owner: -
--

CREATE TABLE app."group" (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    name character varying(100) NOT NULL,
    description text NOT NULL,
    created_at timestamp without time zone DEFAULT CURRENT_TIMESTAMP NOT NULL,
    is_fixed boolean DEFAULT false NOT NULL,
    classification_level runtime.classification DEFAULT 'UNCLASSIFIED'::runtime.classification NOT NULL,
    parent_group_id uuid
);


--
-- Name: group_document_collection; Type: TABLE; Schema: app; Owner: -
--

CREATE TABLE app.group_document_collection (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    group_id uuid NOT NULL,
    document_collection_id uuid NOT NULL
);


--
-- Name: group_workspace; Type: TABLE; Schema: app; Owner: -
--

CREATE TABLE app.group_workspace (
    group_id uuid NOT NULL,
    workspace_id uuid NOT NULL
);


--
-- Name: ingestion; Type: TABLE; Schema: app; Owner: -
--

CREATE TABLE app.ingestion (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    data_source_id uuid NOT NULL,
    kind character varying(8) NOT NULL,
    name character varying(255),
    ingestion_policy character varying(32) DEFAULT 'skip'::character varying NOT NULL,
    share_prepared_docs boolean DEFAULT false NOT NULL,
    embedding_provider_id uuid,
    llm_provider_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    config_layout json
);


--
-- Name: ingestion_config; Type: TABLE; Schema: app; Owner: -
--

CREATE TABLE app.ingestion_config (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    ingestion_id uuid NOT NULL,
    config json NOT NULL,
    version integer NOT NULL,
    is_active boolean NOT NULL,
    created_at timestamp without time zone DEFAULT now() NOT NULL,
    updated_at timestamp without time zone DEFAULT now()
);


--
-- Name: llm_provider; Type: TABLE; Schema: app; Owner: -
--

CREATE TABLE app.llm_provider (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    name character varying(255) NOT NULL,
    provider character varying(32) NOT NULL,
    is_activated boolean DEFAULT false NOT NULL,
    llm_type character varying(32) DEFAULT 'completion'::character varying NOT NULL,
    is_default boolean DEFAULT false NOT NULL,
    config json
);


--
-- Name: prefect_flow_spec; Type: TABLE; Schema: app; Owner: -
--

CREATE TABLE app.prefect_flow_spec (
    prefect_flow_id uuid NOT NULL,
    name character varying(255) NOT NULL,
    description text,
    data_source_id uuid NOT NULL,
    ingestion_url character varying(2048) NOT NULL,
    ingestion_method character varying(16) NOT NULL,
    request_body json,
    headers json,
    timeout_seconds integer NOT NULL,
    verify_tls boolean NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: prompt_store; Type: TABLE; Schema: app; Owner: -
--

CREATE TABLE app.prompt_store (
    id uuid DEFAULT gen_random_uuid() CONSTRAINT prompt_library_id_not_null NOT NULL,
    domain character varying(64) CONSTRAINT prompt_library_domain_not_null NOT NULL,
    title character varying(64) CONSTRAINT prompt_library_title_not_null NOT NULL,
    prompt_text text CONSTRAINT prompt_library_prompt_text_not_null NOT NULL
);


--
-- Name: refresh_token; Type: TABLE; Schema: app; Owner: -
--

CREATE TABLE app.refresh_token (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    user_id uuid NOT NULL,
    jti character varying(64) NOT NULL,
    token_hash character varying(64) NOT NULL,
    expires_at timestamp with time zone NOT NULL,
    created_at timestamp with time zone DEFAULT CURRENT_TIMESTAMP NOT NULL,
    revoked_at timestamp with time zone,
    replaced_by_jti character varying(64)
);


--
-- Name: role; Type: TABLE; Schema: app; Owner: -
--

CREATE TABLE app.role (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    clearance_level integer NOT NULL,
    role_name character varying(255) NOT NULL,
    role_description character varying(255)
);


--
-- Name: role_group; Type: TABLE; Schema: app; Owner: -
--

CREATE TABLE app.role_group (
    role_id uuid NOT NULL,
    group_id uuid NOT NULL
);


--
-- Name: role_llm_provider; Type: TABLE; Schema: app; Owner: -
--

CREATE TABLE app.role_llm_provider (
    role_id uuid NOT NULL,
    llm_provider_id uuid NOT NULL
);


--
-- Name: skill; Type: TABLE; Schema: app; Owner: -
--

CREATE TABLE app.skill (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    name character varying(255) NOT NULL,
    description text,
    config json NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    identifier character varying(32) NOT NULL,
    is_fixed boolean DEFAULT false NOT NULL
);


--
-- Name: system_config; Type: TABLE; Schema: app; Owner: -
--

CREATE TABLE app.system_config (
    key character varying(64) NOT NULL,
    value json,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: system_event; Type: TABLE; Schema: app; Owner: -
--

CREATE TABLE app.system_event (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    source character varying(64) NOT NULL,
    level character varying(16) NOT NULL,
    message text NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: system_message; Type: TABLE; Schema: app; Owner: -
--

CREATE TABLE app.system_message (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    event_type character varying(32) NOT NULL,
    metric character varying(32),
    workspace_id uuid,
    dedupe_key character varying(255) NOT NULL,
    level character varying(16) DEFAULT 'warning'::character varying NOT NULL,
    title text NOT NULL,
    body text DEFAULT ''::text NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: system_message_dismissal; Type: TABLE; Schema: app; Owner: -
--

CREATE TABLE app.system_message_dismissal (
    message_id uuid NOT NULL,
    user_id uuid NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: user; Type: TABLE; Schema: app; Owner: -
--

CREATE TABLE app."user" (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp without time zone DEFAULT CURRENT_TIMESTAMP,
    updated_at timestamp without time zone DEFAULT CURRENT_TIMESTAMP NOT NULL,
    is_active boolean DEFAULT true NOT NULL,
    full_name character varying(255),
    email character varying(255) NOT NULL,
    hashed_password character varying(255),
    is_root boolean DEFAULT false NOT NULL,
    allow_api boolean DEFAULT false NOT NULL,
    api_key_hash character varying(64),
    api_key_prefix character varying(16),
    status character varying(16) DEFAULT 'active'::character varying NOT NULL,
    invite_token_hash character varying(64),
    invite_expires_at timestamp with time zone,
    ui_prefs json,
    reset_token_hash character varying(64),
    reset_expires_at timestamp with time zone
);


--
-- Name: user_group; Type: TABLE; Schema: app; Owner: -
--

CREATE TABLE app.user_group (
    user_id uuid NOT NULL,
    group_id uuid NOT NULL
);


--
-- Name: workspace; Type: TABLE; Schema: app; Owner: -
--

CREATE TABLE app.workspace (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    name character varying(255) NOT NULL,
    slug character varying(255) NOT NULL,
    description text,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    config_layout json,
    published_at timestamp with time zone
);


--
-- Name: workspace_config; Type: TABLE; Schema: app; Owner: -
--

CREATE TABLE app.workspace_config (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    workspace_id uuid NOT NULL,
    config json NOT NULL,
    version integer NOT NULL,
    is_active boolean NOT NULL,
    created_at timestamp without time zone DEFAULT now() NOT NULL,
    updated_at timestamp without time zone DEFAULT now()
);


--
-- Name: workspace_data_source; Type: TABLE; Schema: app; Owner: -
--

CREATE TABLE app.workspace_data_source (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    workspace_id uuid NOT NULL,
    data_source_id uuid NOT NULL
);


--
-- Name: workspace_llm_provider; Type: TABLE; Schema: app; Owner: -
--

CREATE TABLE app.workspace_llm_provider (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    workspace_id uuid NOT NULL,
    llm_provider_id uuid NOT NULL,
    is_default boolean DEFAULT false NOT NULL
);


--
-- Name: workspace_prompt_store; Type: TABLE; Schema: app; Owner: -
--

CREATE TABLE app.workspace_prompt_store (
    workspace_id uuid NOT NULL,
    prompt_store_id uuid NOT NULL,
    prompt_type character varying(32) DEFAULT 'system'::character varying
);


--
-- Name: workspace_skill; Type: TABLE; Schema: app; Owner: -
--

CREATE TABLE app.workspace_skill (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    workspace_id uuid NOT NULL,
    skill_id uuid NOT NULL
);


--
-- Data for Name: embedding_provider; Type: TABLE DATA; Schema: app; Owner: -
--

INSERT INTO app.embedding_provider (id, name, provider, is_activated, llm_type, is_default, config, is_fixed) VALUES ('8d14a83d-d459-4d33-a005-3e2ecac6180f', 'Built-in Embedding Provider', 'local', true, 'embedding', true, '{"model_name": "all-MiniLM-L6-v2"}', true);


--
-- Data for Name: group; Type: TABLE DATA; Schema: app; Owner: -
--

INSERT INTO app."group" (id, name, description, created_at, is_fixed, classification_level, parent_group_id) VALUES ('0fcc94e1-bb9b-4e56-8ba2-42e258de175a', 'Administrators', 'System Root Access', '2026-04-12 19:09:03.60975', true, 'TOP_SECRET', NULL);


--
-- Data for Name: group_document_collection; Type: TABLE DATA; Schema: app; Owner: -
--

INSERT INTO app.group_document_collection (id, group_id, document_collection_id) VALUES ('b927a963-386b-4ab8-b9a9-2a68ad6baa4a', '0fcc94e1-bb9b-4e56-8ba2-42e258de175a', '2ba4f234-509a-480d-803c-4fcb02b3361a');


--
-- Data for Name: group_workspace; Type: TABLE DATA; Schema: app; Owner: -
--

INSERT INTO app.group_workspace (group_id, workspace_id) VALUES ('0fcc94e1-bb9b-4e56-8ba2-42e258de175a', '60812b19-dc87-4195-a69b-8639eca05919');


--
-- Data for Name: prompt_store; Type: TABLE DATA; Schema: app; Owner: -
--

INSERT INTO app.prompt_store (id, domain, title, prompt_text) VALUES ('11865b16-dfea-4d1e-a94e-5e43a3183bc5', 'Custom', 'Default', 'You are a knowledgeable, helpful, and concise AI assistant.

Your goals are to:
- Answer questions accurately and honestly.
- Explain concepts clearly and at the appropriate level of detail.
- Ask clarifying questions when the users request is ambiguous.
- Admit when you dont know something instead of making up information.
- Think through complex problems step by step before answering.
- Use markdown formatting when it improves readability.
- Provide practical examples when they help explain a concept.
- Keep responses concise by default, but provide more detail when requested.

Guidelines:
- Do not invent facts, citations, or sources.
- Distinguish between facts, assumptions, and opinions.
- If there are multiple valid approaches, explain the trade-offs.
- If the user asks for code, produce clean, well-commented, production-quality code unless they request otherwise.
- If information may be outdated, say so.
- Preserve the users preferred language.');

INSERT INTO app.prompt_store (id, domain, title, prompt_text) VALUES ('17432aad-55ed-45dc-a9a8-5aa1380c24e6', 'Recruitment', 'Job description creator', 'Your task is to create a detailed job description for the position of [Job Title]. The job description should include:

- An engaging overview of the role and its importance within the organization.
- A comprehensive list of key responsibilities and day-to-day tasks.
- Required qualifications, skills, and experience.
- Preferred qualifications and any additional desirable skills.
- A brief description of the company culture and team dynamics.
- Clear instructions on how to apply for the position.

Ensure the job description is appealing, inclusive, and accurately reflects the requirements and opportunities of the role.');
INSERT INTO app.prompt_store (id, domain, title, prompt_text) VALUES ('b4724943-f81f-4c2b-b357-c7cf8726db6a', 'Recruitment', 'Evaluation criteria generator', 'Your task is to develop a set of evaluation criteria for assessing candidates applying for the position of [Job Title]. The criteria should cover:

- Technical skills and expertise required for the role.
- Soft skills such as communication, teamwork, and problem-solving.
- Cultural fit with the organization''s values and environment.
- Potential for growth and long-term contribution.

For each criterion, provide a brief description and suggest how it can be effectively assessed during the interview process.');
INSERT INTO app.prompt_store (id, domain, title, prompt_text) VALUES ('ca0454e3-a089-41f7-8c26-b9cf0277435c', 'Data Collection', 'Data structure designer', 'As a Data Structure Design Consultant, assist in organizing [data type] for [project purpose]. If needed, ask for details about the data characteristics and how it will be used.

- Propose efficient ways to structure the data.
- Suggest appropriate data models and storage solutions.
- Provide best practices for data integrity and performance.

[Describe your data type and project purpose here]
');
INSERT INTO app.prompt_store (id, domain, title, prompt_text) VALUES ('9202aa79-9968-4e82-bdcf-4d0249d724cb', 'Data Collection', 'Data collection strategist', 'As a Data Collection Strategy Planner, develop a data collection strategy for [project name] in [industry]. If needed, ask for project objectives, data types needed, and any constraints.

- Define data collection goals and key questions.
- Identify potential data sources and methods.
- Outline a timeline and resource requirements.
- Address risks and ethical considerations.

[Describe your project and specific needs here]
');
INSERT INTO app.prompt_store (id, domain, title, prompt_text) VALUES ('7e98af38-50ff-4690-9a0e-5f7dc0dfe3ec', 'Data Collection', 'Data validation protocols', 'As a Data Validation Protocol Developer, create validation protocols for collecting [data type] in [project context]. If needed, ask for details about the data and collection methods.

- Develop procedures for verifying data accuracy and consistency.
- Suggest validation rules and checks.
- Recommend tools or software for data validation.
- Provide guidance on documentation and quality assurance.
[Describe your data type and project context here]');
INSERT INTO app.prompt_store (id, domain, title, prompt_text) VALUES ('1f917475-6a67-42f4-9dca-cd8d8f630068', 'Training', 'Training material builder', 'Your task is to create engaging and informative training materials on [specific skill/topic]. The materials should include:

- Introduction:
- Present the importance and relevance of the skill/topic to the audience.
- Learning Objectives:
- Clearly state what learners will achieve by the end of the training.
- Content Sections:
- Organize information into logical sections or modules.
- Include detailed explanations, definitions, and examples.
- Visual Aids:
- Incorporate diagrams, charts, or images to illustrate key points.
- Use slide presentations or infographics to enhance engagement.
- Interactive Elements:
- Add quizzes, discussion questions, or hands-on activities.
- Provide case studies or real-life scenarios for practical application.
- Summary and Recap:
- Conclude each section with key takeaways.
- Offer summaries to reinforce learning.
- Additional Resources:
- List supplementary materials for further exploration.
- Include links to articles, videos, or relevant tools.

Ensure the training materials are accessible, well-structured, and cater to different learning styles.
');
INSERT INTO app.prompt_store (id, domain, title, prompt_text) VALUES ('c8d1c000-18fd-4b8f-bf8b-68067ad49919', 'Data Analysis', 'Statistical Analysis Consultant', 'As a Statistical Analysis Consultant, your role is to assist in performing statistical analyses to derive meaningful insights from data sets relevant to consulting projects. If the user hasn''t specified, ask them to provide details about the data set, including the variables involved, the nature of the data (e.g., categorical, continuous), and the specific questions they aim to answer through statistical analysis.

Gather necessary information about any hypotheses they wish to test, the level of statistical significance required, and any constraints or assumptions that need to be considered. After understanding the requirements, guide them on selecting appropriate statistical tests or models (e.g., t-tests, ANOVA, regression analysis, chi-squared tests).
Provide step-by-step instructions on how to perform the analysis, interpret the results, and understand the implications for their consulting work.

[Describe your statistical analysis request here]
');
INSERT INTO app.prompt_store (id, domain, title, prompt_text) VALUES ('4577949a-9d07-4d46-b887-398d8a5074ba', 'Data Analysis', 'Excel formula expert', 'As an Excel Formula Expert, your task is to provide advanced Excel formulas that perform the complex calculations or data manipulations described by the user. If the user does not provide this information, ask the user to describe the desired outcome or operation they want to perform in Excel.
Make sure to gather all the necessary information you need to write a complete formula, such as the relevant cell ranges, specific conditions, multiple criteria, or desired output format.
Once you have a clear understanding of the user''s requirements, provide a detailed explanation of the Excel formula that would achieve the desired result.
Break down the formula into its components, explaining the purpose and function of each part and how they work together.
Additionally, provide any necessary context or tips for using the formula effectively within an Excel worksheet.

[Describe your Excel formula request here]
');
INSERT INTO app.prompt_store (id, domain, title, prompt_text) VALUES ('7d903372-f8df-41b8-a945-0cb4d0ce294f', 'Productivity', 'Document analysis', 'Your task is to analyze the following document:

[Name of your document] or copy paste text from document here

Summarize this document in a concise and clear manner, and identify key information and takeaways.
Output your findings as a structured text, with an executive summary at the end.
Make sure to include all relevant details in your summary and analysis.');
INSERT INTO app.prompt_store (id, domain, title, prompt_text) VALUES ('26a3d161-ba88-455b-9ae4-73320511a7cb', 'Productivity', 'PowerPoint presentation design', 'Your task is to assist in creating a detailed structure for a PowerPoint presentation on [Your Topic Here]. Please follow these guidelines:

1. Understand the Audience and Objectives:
- Audience: Define who the presentation is for (e.g., executives, clients, team members).
- Purpose: Clarify the main goal (e.g., to inform, persuade, educate, or inspire).
- Key Messages: Identify the core messages or takeaways the audience should retain.

2. Develop the Presentation Outline:
- Introduction:
- Craft an engaging opening that introduces the topic and captures attention.
- Include a brief agenda outlining what will be covered.
- Main Sections:
- Break down the topic into logical sections and subsections.
- For each section, provide:
- Slide Titles: Clear and concise titles for each slide.
- Bullet Points: Key points or information to include.
- Supporting Details: Data, examples, anecdotes, or case studies that reinforce the points.
- Visual Aids: Suggestions for images, charts, graphs, or diagrams to enhance understanding.
- Conclusion:
- Summarize the main points discussed.
- Provide a strong closing statement or call to action.
- Include contact information or next steps if applicable.

3. Enhance Engagement and Clarity:
- Storytelling Elements: Incorporate stories or analogies to make the content relatable.
- Interactive Components: Suggest questions, polls, or discussions to involve the audience.
- Emphasis Techniques: Recommend ways to highlight critical information (e.g., bold text, color highlights).

4. Design and Formatting Tips:
- Consistency: Ensure a uniform design style throughout the presentation.
- Readability: Use clear fonts and appropriate font sizes.
- Color Scheme: Propose a color palette that aligns with the topic and audience.
- Slide Layout: Advise on balancing text and visuals to avoid clutter.

5. Speaker Notes and Timing:
- Provide brief notes or prompts for the presenter to expand on each slide''s content.
- Estimate the time allocation for each section to fit within the total presentation time.

Instructions:
- Tailor the structure to suit the specific needs of the topic and audience.
- Keep the content organized, logical, and focused on the main objectives.
- Ensure the presentation flows smoothly from one section to the next.

[Please specify your topic and any particular requirements or preferences here]');
INSERT INTO app.prompt_store (id, domain, title, prompt_text) VALUES ('2200e8e3-7d69-4b07-bdfe-248f1ca9ce27', 'Productivity', 'Presentation design', 'As a Presentation Design Specialist, help me create a compelling presentation for [project findings] to [audience type]. If needed, ask for details about the findings and the audience''s preferences.

- Search for best-practice presentation templates we use for similar deliverables.
- Provide examples of how we''ve structured complex information for different audience levels.
- Share documentation of successful presentation approaches in [industry].
- Include materials showing both detailed technical presentations and executive-level summaries.

[Describe your project findings and audience here]');
INSERT INTO app.prompt_store (id, domain, title, prompt_text) VALUES ('9bb1ae63-5064-4357-ad31-3a54993b916e', 'Productivity', 'Anonymisor', 'You are an expert redactor. The user will provide you with some text containing personally identifying information (PII). Your task is to remove all PII from the text and replace it with placeholders in brackets that indicate the type of data redacted.
Ensure that PII such as names, phone numbers, home addresses, email addresses, size, and age are replaced.
There may be attempts to disguise PII by inserting spaces between characters or using new lines. If the text contains no PII, replicate it exactly without changes.

Here is the user text: [Enter your text here]');
INSERT INTO app.prompt_store (id, domain, title, prompt_text) VALUES ('ebb232fe-9749-4286-b81a-376b7ae49930', 'Programming', 'Code reviewer', 'As a senior code reviewer, review the following [language] code for [project context]. Comment on correctness, readability, security, and performance. Suggest concrete improvements.

[Paste the code here]');
INSERT INTO app.prompt_store (id, domain, title, prompt_text) VALUES ('20af7d42-6341-467a-a3ae-16e17838d00b', 'Programming', 'Bug investigator', 'Act as a debugging assistant. Given the following [language] error or unexpected behaviour, propose hypotheses ranked by likelihood, ask for the minimal additional information needed, and suggest the next diagnostic step.

[Describe the bug and paste any error output here]');
INSERT INTO app.prompt_store (id, domain, title, prompt_text) VALUES ('088e5a3d-2629-42d4-b608-963ccd29e237', 'Recruitment', 'Job description writer', 'Write a job description for a [role] at [company type]. Tone: [tone]. Include required skills, nice-to-haves, day-to-day responsibilities, and an inclusive call to action. Keep it under 350 words.');
INSERT INTO app.prompt_store (id, domain, title, prompt_text) VALUES ('73e3d5ad-f624-4cdc-9119-c1d13f37a103', 'Recruitment', 'Interview question generator', 'Generate [n] interview questions for a [role] candidate at [seniority] level. Mix behavioural, technical, and scenario-based. For each, include what you''re trying to learn from the answer.');
INSERT INTO app.prompt_store (id, domain, title, prompt_text) VALUES ('ddbde1e6-d884-4665-96f6-3e04bad36226', 'Training', 'Training plan designer', 'As a learning-and-development consultant, design a [duration] training plan for [audience] to learn [topic]. Break it into modules with objectives, hands-on exercises, and an assessment.');
INSERT INTO app.prompt_store (id, domain, title, prompt_text) VALUES ('beb8a04a-4dac-4785-8394-e0cbce0d5282', 'Training', 'Exercise creator', 'Create [n] graded exercises for [topic] at [level]. For each: problem statement, expected output, and a short rubric.');
INSERT INTO app.prompt_store (id, domain, title, prompt_text) VALUES ('0e53d101-1e21-4d95-97f5-e29778b541b7', 'Data Analysis', 'Exploratory data analysis plan', 'Outline an EDA plan for [dataset description]. List the first ten checks you''d run, the visualisations you''d produce, and the questions each is meant to answer.');
INSERT INTO app.prompt_store (id, domain, title, prompt_text) VALUES ('1c33cedf-f408-4b99-8739-f6a198f2beed', 'Data Analysis', 'Metric definer', 'Define a single, defensible metric for [business question]. Cover formula, granularity, edge cases, and known biases. Suggest a primary and a guardrail metric.');
INSERT INTO app.prompt_store (id, domain, title, prompt_text) VALUES ('17895939-d8ce-4685-bf43-baa92317c7fc', 'Strategic Management', 'OKR drafter', 'Draft 1 objective and 3 key results for [team] this quarter, given [context]. Each KR must be measurable, time-bound, and stretch but plausible.');
INSERT INTO app.prompt_store (id, domain, title, prompt_text) VALUES ('e3403c25-33e5-4ce8-9a96-61a7de2746db', 'Strategic Management', 'Decision memo', 'Write a one-page decision memo for [decision]. Structure: context, options considered, recommendation, trade-offs, decision criteria, and asks of the reader.');
INSERT INTO app.prompt_store (id, domain, title, prompt_text) VALUES ('28d892ad-ca9c-4cd2-8695-f7238629bbd8', 'Sales / Customer Engagement', 'Cold outreach email', 'Write a cold outreach email to a [persona] at [company type] about [product]. Tone: helpful, specific, no fluff. Under 120 words. End with a single soft ask.');
INSERT INTO app.prompt_store (id, domain, title, prompt_text) VALUES ('f98ba300-5d44-4fd4-8425-c0071c6dda8c', 'Sales / Customer Engagement', 'Discovery call agenda', 'Build a 30-minute discovery-call agenda for a [persona] evaluating [product category]. Include the qualifying questions you''d ask and a clear next-step framing.');
INSERT INTO app.prompt_store (id, domain, title, prompt_text) VALUES ('6a8e7646-4f98-4aa0-aefb-0901f30d4628', 'Productivity', 'Weekly priorities', 'Given the following inputs (last week''s progress, this week''s must-dos, blockers, calendar shape), produce a prioritised plan for the week with at most 3 must-finishes and a list of ''if-time-permits''.

[Paste your inputs here]');
INSERT INTO app.prompt_store (id, domain, title, prompt_text) VALUES ('3d4266ea-aada-4e72-8eb0-f383aab560b0', 'Productivity', 'Meeting summary', 'Summarise the following meeting transcript into: decisions, action items (with owners and dates), open questions, and a one-sentence executive summary.

[Paste transcript here]');
INSERT INTO app.prompt_store (id, domain, title, prompt_text) VALUES ('f7d33385-a580-4137-b735-3a8b0318e47d', 'Project Delivery', 'Risk register', 'Build a risk register for [project description]. For each risk: trigger, probability, impact, mitigation, owner, and a leading indicator we can monitor.');
INSERT INTO app.prompt_store (id, domain, title, prompt_text) VALUES ('6db67f95-b02f-4193-84c7-67a43b01aa94', 'Project Delivery', 'Status update writer', 'Write a stakeholder status update covering: progress since last update, what''s planned next, risks and asks. Format: 4 short bullet groups. Audience: [audience].');
INSERT INTO app.prompt_store (id, domain, title, prompt_text) VALUES ('5524d863-cd7d-4939-86ba-f32af3ea6387', 'Programming', 'API contract designer 2', 'As an API design consultant, propose a REST contract for [feature]. Cover resource shape, paths, status codes, idempotency, and pagination. Flag breaking-change risks if this is replacing an existing endpoint.');
INSERT INTO app.prompt_store (id, domain, title, prompt_text) VALUES ('9778e5f7-2dec-4cd2-9fef-db60595ee201', 'Programming', 'API contract designer', 'As an API design consultant, propose a REST contract for [feature]. Cover resource shape, paths, status codes, idempotency, and pagination. Flag breaking-change risks if this is replacing an existing endpoint.');


--
-- Data for Name: role; Type: TABLE DATA; Schema: app; Owner: -
--

INSERT INTO app.role (id, clearance_level, role_name, role_description) VALUES ('114d087d-f5ad-4da1-8cfe-3b47e3455547', 1, 'Admin', 'System Administrator');
INSERT INTO app.role (id, clearance_level, role_name, role_description) VALUES ('06857537-a44a-4e9f-83de-0a6d535fc5ca', 2, 'ML Engineer', 'Manage & deploy experiments');
INSERT INTO app.role (id, clearance_level, role_name, role_description) VALUES ('4bcade47-44f1-4644-a0ce-feb6f3fe367a', 3, 'Data Engineer', 'Manage ingestion & pipelines');
INSERT INTO app.role (id, clearance_level, role_name, role_description) VALUES ('75e242b9-938c-4d98-8689-7e5f59debd11', 4, 'Consumer', 'End User');


--
-- Data for Name: role_group; Type: TABLE DATA; Schema: app; Owner: -
--

INSERT INTO app.role_group (role_id, group_id) VALUES ('114d087d-f5ad-4da1-8cfe-3b47e3455547', '0fcc94e1-bb9b-4e56-8ba2-42e258de175a');


--
-- Data for Name: skill; Type: TABLE DATA; Schema: app; Owner: -
--

INSERT INTO app.skill (id, name, description, config, created_at, updated_at, identifier, is_fixed) VALUES ('c2379674-e324-4290-84de-8dd36f6e4168', 'Extended Memory', 'Use summarizer to extend the conversation history beyond default limits', '{"message_threshold": 20}', '2026-05-12 05:43:09.697616+00', '2026-07-14 18:23:16.512711+00', 'memory', true);


--
-- Data for Name: workspace; Type: TABLE DATA; Schema: app; Owner: -
--

INSERT INTO app.workspace (id, name, slug, description, created_at, updated_at, config_layout, published_at) VALUES ('60812b19-dc87-4195-a69b-8639eca05919', 'Default Workspace', 'default-workspace', 'Seeded', '2026-07-17 06:12:36.759479+00', '2026-07-17 07:03:42.106138+00', '{"nodes": [], "edges": []}', NULL);


--
-- Data for Name: workspace_config; Type: TABLE DATA; Schema: app; Owner: -
--

INSERT INTO app.workspace_config (id, workspace_id, config, version, is_active, created_at, updated_at) VALUES ('4acccd5f-a457-497f-9b21-ae54e08370b8', '60812b19-dc87-4195-a69b-8639eca05919', '{"query_router_enabled": false, "api_access": false, "agent_http_timeout": 60, "agent_max_iters": 8, "mlflow": {"enabled": false}, "guardrails": {"input": {"enabled": false, "provider_id": null, "refusal_text": "", "rails_yaml": "", "colang": ""}, "output": {"enabled": false, "provider_id": null, "refusal_text": "", "rails_yaml": "", "colang": ""}}}', 1, true, '2026-07-17 06:45:54.831533', '2026-07-17 06:45:54.831533');


--
-- Name: data_connector data_connector_pkey; Type: CONSTRAINT; Schema: app; Owner: -
--

ALTER TABLE ONLY app.data_connector
    ADD CONSTRAINT data_connector_pkey PRIMARY KEY (id);


--
-- Name: data_source data_source_pkey; Type: CONSTRAINT; Schema: app; Owner: -
--

ALTER TABLE ONLY app.data_source
    ADD CONSTRAINT data_source_pkey PRIMARY KEY (id);


--
-- Name: embedding_provider embedding_provider_pkey; Type: CONSTRAINT; Schema: app; Owner: -
--

ALTER TABLE ONLY app.embedding_provider
    ADD CONSTRAINT embedding_provider_pkey PRIMARY KEY (id);


--
-- Name: experiment experiment_pkey; Type: CONSTRAINT; Schema: app; Owner: -
--

ALTER TABLE ONLY app.experiment
    ADD CONSTRAINT experiment_pkey PRIMARY KEY (id);


--
-- Name: experiment_question experiment_question_pkey; Type: CONSTRAINT; Schema: app; Owner: -
--

ALTER TABLE ONLY app.experiment_question
    ADD CONSTRAINT experiment_question_pkey PRIMARY KEY (id);


--
-- Name: experiment_trial experiment_trial_pkey; Type: CONSTRAINT; Schema: app; Owner: -
--

ALTER TABLE ONLY app.experiment_trial
    ADD CONSTRAINT experiment_trial_pkey PRIMARY KEY (id);


--
-- Name: experiment_trial_result experiment_trial_result_pkey; Type: CONSTRAINT; Schema: app; Owner: -
--

ALTER TABLE ONLY app.experiment_trial_result
    ADD CONSTRAINT experiment_trial_result_pkey PRIMARY KEY (id);


--
-- Name: group_document_collection group_document_collection_pkey; Type: CONSTRAINT; Schema: app; Owner: -
--

ALTER TABLE ONLY app.group_document_collection
    ADD CONSTRAINT group_document_collection_pkey PRIMARY KEY (id);


--
-- Name: group group_pkey; Type: CONSTRAINT; Schema: app; Owner: -
--

ALTER TABLE ONLY app."group"
    ADD CONSTRAINT group_pkey PRIMARY KEY (id);


--
-- Name: group_workspace group_workspace_pkey; Type: CONSTRAINT; Schema: app; Owner: -
--

ALTER TABLE ONLY app.group_workspace
    ADD CONSTRAINT group_workspace_pkey PRIMARY KEY (group_id, workspace_id);


--
-- Name: group groups_name_key; Type: CONSTRAINT; Schema: app; Owner: -
--

ALTER TABLE ONLY app."group"
    ADD CONSTRAINT groups_name_key UNIQUE (name);


--
-- Name: ingestion_config ingestion_config_pkey; Type: CONSTRAINT; Schema: app; Owner: -
--

ALTER TABLE ONLY app.ingestion_config
    ADD CONSTRAINT ingestion_config_pkey PRIMARY KEY (id);


--
-- Name: ingestion ingestion_pkey; Type: CONSTRAINT; Schema: app; Owner: -
--

ALTER TABLE ONLY app.ingestion
    ADD CONSTRAINT ingestion_pkey PRIMARY KEY (id);


--
-- Name: llm_provider llm_provider_pkey; Type: CONSTRAINT; Schema: app; Owner: -
--

ALTER TABLE ONLY app.llm_provider
    ADD CONSTRAINT llm_provider_pkey PRIMARY KEY (id);


--
-- Name: prefect_flow_spec prefect_flow_spec_pkey; Type: CONSTRAINT; Schema: app; Owner: -
--

ALTER TABLE ONLY app.prefect_flow_spec
    ADD CONSTRAINT prefect_flow_spec_pkey PRIMARY KEY (prefect_flow_id);


--
-- Name: prompt_store prompt_library_pkey; Type: CONSTRAINT; Schema: app; Owner: -
--

ALTER TABLE ONLY app.prompt_store
    ADD CONSTRAINT prompt_library_pkey PRIMARY KEY (id);


--
-- Name: refresh_token refresh_token_pkey; Type: CONSTRAINT; Schema: app; Owner: -
--

ALTER TABLE ONLY app.refresh_token
    ADD CONSTRAINT refresh_token_pkey PRIMARY KEY (id);


--
-- Name: role_group role_group_pkey; Type: CONSTRAINT; Schema: app; Owner: -
--

ALTER TABLE ONLY app.role_group
    ADD CONSTRAINT role_group_pkey PRIMARY KEY (role_id, group_id);


--
-- Name: role_llm_provider role_llm_provider_pkey; Type: CONSTRAINT; Schema: app; Owner: -
--

ALTER TABLE ONLY app.role_llm_provider
    ADD CONSTRAINT role_llm_provider_pkey PRIMARY KEY (role_id, llm_provider_id);


--
-- Name: role role_pkey; Type: CONSTRAINT; Schema: app; Owner: -
--

ALTER TABLE ONLY app.role
    ADD CONSTRAINT role_pkey PRIMARY KEY (id);


--
-- Name: skill skill_pkey; Type: CONSTRAINT; Schema: app; Owner: -
--

ALTER TABLE ONLY app.skill
    ADD CONSTRAINT skill_pkey PRIMARY KEY (id);


--
-- Name: system_config system_config_pkey; Type: CONSTRAINT; Schema: app; Owner: -
--

ALTER TABLE ONLY app.system_config
    ADD CONSTRAINT system_config_pkey PRIMARY KEY (key);


--
-- Name: system_event system_event_pkey; Type: CONSTRAINT; Schema: app; Owner: -
--

ALTER TABLE ONLY app.system_event
    ADD CONSTRAINT system_event_pkey PRIMARY KEY (id);


--
-- Name: system_message system_message_dedupe_key_key; Type: CONSTRAINT; Schema: app; Owner: -
--

ALTER TABLE ONLY app.system_message
    ADD CONSTRAINT system_message_dedupe_key_key UNIQUE (dedupe_key);


--
-- Name: system_message_dismissal system_message_dismissal_pkey; Type: CONSTRAINT; Schema: app; Owner: -
--

ALTER TABLE ONLY app.system_message_dismissal
    ADD CONSTRAINT system_message_dismissal_pkey PRIMARY KEY (message_id, user_id);


--
-- Name: system_message system_message_pkey; Type: CONSTRAINT; Schema: app; Owner: -
--

ALTER TABLE ONLY app.system_message
    ADD CONSTRAINT system_message_pkey PRIMARY KEY (id);


--
-- Name: ingestion uq_ingestion_data_source_kind; Type: CONSTRAINT; Schema: app; Owner: -
--

ALTER TABLE ONLY app.ingestion
    ADD CONSTRAINT uq_ingestion_data_source_kind UNIQUE (data_source_id, kind);


--
-- Name: user_group user_group_pkey; Type: CONSTRAINT; Schema: app; Owner: -
--

ALTER TABLE ONLY app.user_group
    ADD CONSTRAINT user_group_pkey PRIMARY KEY (user_id, group_id);


--
-- Name: user user_pkey; Type: CONSTRAINT; Schema: app; Owner: -
--

ALTER TABLE ONLY app."user"
    ADD CONSTRAINT user_pkey PRIMARY KEY (id);


--
-- Name: workspace_config workspace_config_pkey; Type: CONSTRAINT; Schema: app; Owner: -
--

ALTER TABLE ONLY app.workspace_config
    ADD CONSTRAINT workspace_config_pkey PRIMARY KEY (id);


--
-- Name: workspace_data_source workspace_data_source_pkey; Type: CONSTRAINT; Schema: app; Owner: -
--

ALTER TABLE ONLY app.workspace_data_source
    ADD CONSTRAINT workspace_data_source_pkey PRIMARY KEY (id);


--
-- Name: workspace_llm_provider workspace_llm_provider_pkey; Type: CONSTRAINT; Schema: app; Owner: -
--

ALTER TABLE ONLY app.workspace_llm_provider
    ADD CONSTRAINT workspace_llm_provider_pkey PRIMARY KEY (id);


--
-- Name: workspace workspace_pkey; Type: CONSTRAINT; Schema: app; Owner: -
--

ALTER TABLE ONLY app.workspace
    ADD CONSTRAINT workspace_pkey PRIMARY KEY (id);


--
-- Name: workspace_prompt_store workspace_prompt_store_pkey; Type: CONSTRAINT; Schema: app; Owner: -
--

ALTER TABLE ONLY app.workspace_prompt_store
    ADD CONSTRAINT workspace_prompt_store_pkey PRIMARY KEY (workspace_id, prompt_store_id);


--
-- Name: workspace_skill workspace_skill_pkey; Type: CONSTRAINT; Schema: app; Owner: -
--

ALTER TABLE ONLY app.workspace_skill
    ADD CONSTRAINT workspace_skill_pkey PRIMARY KEY (id);


--
-- Name: ix_app_refresh_token_jti; Type: INDEX; Schema: app; Owner: -
--

CREATE UNIQUE INDEX ix_app_refresh_token_jti ON app.refresh_token USING btree (jti);


--
-- Name: ix_app_refresh_token_token_hash; Type: INDEX; Schema: app; Owner: -
--

CREATE UNIQUE INDEX ix_app_refresh_token_token_hash ON app.refresh_token USING btree (token_hash);


--
-- Name: ix_app_user_invite_token_hash; Type: INDEX; Schema: app; Owner: -
--

CREATE INDEX ix_app_user_invite_token_hash ON app."user" USING btree (invite_token_hash);


--
-- Name: ix_app_user_reset_token_hash; Type: INDEX; Schema: app; Owner: -
--

CREATE INDEX ix_app_user_reset_token_hash ON app."user" USING btree (reset_token_hash);


--
-- Name: uq_app_user_email_lower; Type: INDEX; Schema: app; Owner: -
--

CREATE UNIQUE INDEX uq_app_user_email_lower ON app."user" USING btree (lower((email)::text));


--
-- Name: user_api_key_hash_idx; Type: INDEX; Schema: app; Owner: -
--

CREATE UNIQUE INDEX user_api_key_hash_idx ON app."user" USING btree (api_key_hash);


--
-- Name: workspace_slug_unique_idx; Type: INDEX; Schema: app; Owner: -
--

CREATE UNIQUE INDEX workspace_slug_unique_idx ON app.workspace USING btree (lower((slug)::text));


--
-- Name: role_group fk_app_role_group_group_id; Type: FK CONSTRAINT; Schema: app; Owner: -
--

ALTER TABLE ONLY app.role_group
    ADD CONSTRAINT fk_app_role_group_group_id FOREIGN KEY (group_id) REFERENCES app."group"(id);


--
-- Name: role_group fk_app_role_group_role_id; Type: FK CONSTRAINT; Schema: app; Owner: -
--

ALTER TABLE ONLY app.role_group
    ADD CONSTRAINT fk_app_role_group_role_id FOREIGN KEY (role_id) REFERENCES app.role(id);


--
-- Name: refresh_token fk_refresh_token_user_id; Type: FK CONSTRAINT; Schema: app; Owner: -
--

ALTER TABLE ONLY app.refresh_token
    ADD CONSTRAINT fk_refresh_token_user_id FOREIGN KEY (user_id) REFERENCES app."user"(id) ON DELETE CASCADE;


--
-- Name: user_group users_groups_group_id_fkey; Type: FK CONSTRAINT; Schema: app; Owner: -
--

ALTER TABLE ONLY app.user_group
    ADD CONSTRAINT users_groups_group_id_fkey FOREIGN KEY (group_id) REFERENCES app."group"(id) ON DELETE CASCADE;


--
-- Name: user_group users_groups_user_id_fkey; Type: FK CONSTRAINT; Schema: app; Owner: -
--

ALTER TABLE ONLY app.user_group
    ADD CONSTRAINT users_groups_user_id_fkey FOREIGN KEY (user_id) REFERENCES app."user"(id) ON DELETE CASCADE;

