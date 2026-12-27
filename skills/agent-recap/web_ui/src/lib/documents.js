const KINDS = [['prd', 'PRD'], ['adr', 'ADR'], ['spec', 'Technical Spec'], ['jira', 'Jira Ticket']];

const REASONS = {
  not_pushed: 'Not pushed yet',
  no_remote: 'No GitHub or GitLab remote',
  unknown_host: 'Not on GitHub or GitLab',
  no_jira: 'Jira address not set',
};

const safeUrl = (url) => (/^https?:\/\//i.test(url || '') ? url : null);

/** The rows of the list, always in the same order, or null for data from before there was one. */
export function documentRows({documents}) {
  if (!Array.isArray(documents)) return null;
  return KINDS.map(([kind, label]) => {
    const {items = [], more = 0} = documents.find((row) => row.kind === kind) || {};
    return {
      kind, label, more,
      items: items.map(({name, path, url, why}) => ({
        name, title: path || name, url: safeUrl(url), reason: safeUrl(url) ? '' : REASONS[why] || 'No link found',
      })),
    };
  });
}

/** Whether tickets were found that only lack the address of their Jira. */
export const needsJira = (rows) => rows.some(({kind, items}) => kind === 'jira' && items.some((item) => !item.url));
