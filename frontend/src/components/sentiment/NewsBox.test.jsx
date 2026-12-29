import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import NewsBox from './NewsBox';

const render = (link) => renderToStaticMarkup(<NewsBox title="Title" link={link} />);

describe('NewsBox', () => {
  it('links to a web page', () => {
    expect(render('https://example.com/a')).toContain('href="https://example.com/a"');
  });

  it.each(['javascript:alert(1)', '//example.com', '/\\example.com', '', null, undefined])(
    'does not link to %s',
    (link) => {
      const html = render(link);
      expect(html).toContain('Title');
      expect(html).not.toContain('href');
    }
  );
});
