// T15 目录分页辅助：只在显式归档等需要“同资源全部已知版本”的动作中读取全部页。
// 普通浏览仍按页请求，避免首屏加载全部历史；服务端 total 是终止条件，异常分页有上限保护。
import type { Page, PageQuery } from "../../domain/agent-common";

const MAX_PAGES = 1_000;

export async function readAllPages<T>(
  fetchPage: (query: PageQuery) => Promise<Page<T>>,
  pageSize = 100,
): Promise<T[]> {
  const items: T[] = [];
  for (let page = 1; page <= MAX_PAGES; page += 1) {
    const result = await fetchPage({ page, pageSize });
    items.push(...result.items);
    if (items.length >= result.total || result.items.length === 0) {
      return items;
    }
  }
  throw new Error("目录分页超过安全上限，未执行归档");
}
