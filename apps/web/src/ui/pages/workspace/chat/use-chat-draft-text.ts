import { useCallback, useRef, useState } from "react";

function unique(values: string[]): string[] {
  return [...new Set(values)];
}

export function useChatDraftText(activeKey: string) {
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  const [references, setReferences] = useState<Record<string, string[]>>({});
  const draftVersionRef = useRef<Record<string, number>>({});

  const bumpDraftVersion = useCallback((key: string) => {
    draftVersionRef.current[key] = (draftVersionRef.current[key] ?? 0) + 1;
  }, []);

  const getDraftVersion = useCallback((key: string) => draftVersionRef.current[key] ?? 0, []);

  const setDraft = useCallback(
    (value: string, key?: string) => {
      const targetKey = key ?? activeKey;
      bumpDraftVersion(targetKey);
      setDrafts((current) => {
        if (value === "") {
          if (!(targetKey in current)) return current;
          const next = { ...current };
          delete next[targetKey];
          return next;
        }
        if (current[targetKey] === value) return current;
        return { ...current, [targetKey]: value };
      });
    },
    [activeKey, bumpDraftVersion],
  );

  const setPendingReferences = useCallback(
    (reportIds: string[]) => {
      setReferences((current) => {
        const nextIds = unique(reportIds);
        if (nextIds.length === 0) {
          if (!(activeKey in current)) return current;
          const next = { ...current };
          delete next[activeKey];
          return next;
        }
        return { ...current, [activeKey]: nextIds };
      });
    },
    [activeKey],
  );

  const addPendingReference = useCallback(
    (reportId: string, key: string = activeKey) => {
      setReferences((current) => {
        const existing = current[key] ?? [];
        if (existing.includes(reportId)) return current;
        return { ...current, [key]: [...existing, reportId] };
      });
    },
    [activeKey],
  );

  const removePendingReference = useCallback(
    (reportId: string) => {
      setReferences((current) => {
        const existing = current[activeKey] ?? [];
        if (!existing.includes(reportId)) return current;
        const nextIds = existing.filter((id) => id !== reportId);
        const next = { ...current };
        if (nextIds.length === 0) delete next[activeKey];
        else next[activeKey] = nextIds;
        return next;
      });
    },
    [activeKey],
  );

  const moveTextAndRefs = useCallback((fromKey: string, toKey: string) => {
    setDrafts((current) => {
      const moving = current[fromKey];
      if (moving === undefined) return current;
      const next = { ...current };
      if (!(toKey in next)) next[toKey] = moving;
      delete next[fromKey];
      return next;
    });
    setReferences((current) => {
      const moving = current[fromKey] ?? [];
      if (moving.length === 0) return current;
      const next = { ...current, [toKey]: unique([...(current[toKey] ?? []), ...moving]) };
      delete next[fromKey];
      return next;
    });
  }, []);

  const clearTextAndRefs = useCallback(
    (key: string) => {
      bumpDraftVersion(key);
      setDrafts((current) => {
        if (!(key in current)) return current;
        const next = { ...current };
        delete next[key];
        return next;
      });
      setReferences((current) => {
        if (!(key in current)) return current;
        const next = { ...current };
        delete next[key];
        return next;
      });
    },
    [bumpDraftVersion],
  );

  const clearSent = useCallback(
    (key: string, expectedTextVersion: number, sentReportIds: readonly string[]) => {
      if ((draftVersionRef.current[key] ?? 0) === expectedTextVersion) {
        bumpDraftVersion(key);
        setDrafts((current) => {
          if (!(key in current)) return current;
          const next = { ...current };
          delete next[key];
          return next;
        });
      }
      if (sentReportIds.length > 0) {
        const sentSet = new Set(sentReportIds);
        setReferences((current) => {
          const existing = current[key];
          if (!existing) return current;
          const remaining = existing.filter((id) => !sentSet.has(id));
          const next = { ...current };
          if (remaining.length === 0) delete next[key];
          else next[key] = remaining;
          return next;
        });
      }
    },
    [bumpDraftVersion],
  );

  return {
    draft: drafts[activeKey] ?? "",
    pendingReferences: references[activeKey] ?? [],
    setDraft,
    setPendingReferences,
    addPendingReference,
    removePendingReference,
    getDraftVersion,
    moveTextAndRefs,
    clearTextAndRefs,
    clearSent,
  };
}
