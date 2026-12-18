import {
  keepPreviousData,
  useInfiniteQuery,
  useMutation,
  useQuery,
  useQueryClient,
} from '@tanstack/react-query'
import { useEffect, useRef } from 'react'
import { API_URL, api, unwrap, unwrapOrNull, type Schemas } from './client'

export type Niche = Schemas['NicheOut']
export type Job = Schemas['JobOut']
export type JobKind = Job['kind']
export type Analysis = Schemas['AnalysisOut']
export type PainPoint = Schemas['PainPointOut']
export type Post = Schemas['PostOut']
export type TrendPoint = Schemas['TrendPoint']
export type CategoryCount = Schemas['CategoryCount']
export type Themes = Schemas['ThemesOut']
export type Bucket = 'day' | 'week' | 'month'

const ACTIVE = ['queued', 'running']
export const isActive = (job: Job) => ACTIVE.includes(job.status)

export function useMe() {
  return useQuery({
    queryKey: ['me'],
    queryFn: async () => unwrap(await api.GET('/me')),
    retry: false,
    staleTime: 5 * 60_000,
  })
}

export function useLogout() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async () => {
      await api.POST('/auth/logout')
    },
    onSuccess: () => qc.clear(),
  })
}

export function useNiches() {
  return useQuery({
    queryKey: ['niches'],
    queryFn: async () => unwrap(await api.GET('/niches')),
  })
}

export function useNiche(id: string) {
  return useQuery({
    queryKey: ['niche', id],
    queryFn: async () => unwrap(await api.GET('/niches/{niche_id}', { params: { path: { niche_id: id } } })),
    retry: false,
  })
}

export function useCreateNiche() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (body: { name: string; subreddits: string[] }) =>
      unwrap(await api.POST('/niches', { body })),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['niches'] }),
  })
}

export function useDeleteNiche() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (id: string) => {
      const res = await api.DELETE('/niches/{niche_id}', { params: { path: { niche_id: id } } })
      if (!res.response.ok) unwrap({ response: res.response, error: res.error })
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: ['niches'] }),
  })
}

/** Recent jobs for a niche. Polls every 2s while anything is queued or running. */
export function useNicheJobs(nicheId: string) {
  const qc = useQueryClient()
  const query = useQuery({
    queryKey: ['jobs', nicheId],
    queryFn: async () =>
      unwrap(await api.GET('/niches/{niche_id}/jobs', { params: { path: { niche_id: nicheId } } })),
    refetchInterval: (q) => (q.state.data?.some(isActive) ? 2000 : false),
  })

  // When a job finishes, the data it produced is stale: refetch it.
  const seen = useRef<Map<string, string>>(new Map())
  useEffect(() => {
    for (const job of query.data ?? []) {
      const before = seen.current.get(job.id)
      if (before && ACTIVE.includes(before) && job.status === 'complete') {
        qc.invalidateQueries({ queryKey: ['insights', nicheId] })
      }
      seen.current.set(job.id, job.status)
    }
  }, [query.data, nicheId, qc])

  return query
}

export function useStartJob(nicheId: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (kind: JobKind) =>
      unwrap(await api.POST('/jobs', { body: { niche_id: nicheId, kind } })),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['jobs', nicheId] }),
  })
}

export function usePauseJob() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (id: string) =>
      unwrap(await api.POST('/jobs/{job_id}/pause', { params: { path: { job_id: id } } })),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['jobs'] }),
  })
}

export function useResumeJob() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (id: string) =>
      unwrap(await api.POST('/jobs/{job_id}/resume', { params: { path: { job_id: id } } })),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['jobs'] }),
  })
}

const HEARTBEAT_MS = 15_000

/**
 * Tells the API the site is still open so running jobs keep going. When the tab closes or
 * reloads, a beacon pauses them at once; if the pings just stop (crash, laptop asleep),
 * the worker pauses them itself after a couple of minutes.
 */
export function useJobPresence(enabled: boolean) {
  useEffect(() => {
    if (!enabled) return
    const ping = () => void api.POST('/jobs/heartbeat')
    ping()
    const timer = window.setInterval(ping, HEARTBEAT_MS)
    const onPageHide = () => navigator.sendBeacon(`${API_URL}/jobs/pause`)
    window.addEventListener('pagehide', onPageHide)
    return () => {
      window.clearInterval(timer)
      window.removeEventListener('pagehide', onPageHide)
    }
  }, [enabled])
}

const path = (niche_id: string) => ({ params: { path: { niche_id } } })

export function useAnalysis(nicheId: string) {
  return useQuery({
    queryKey: ['insights', nicheId, 'analysis'],
    queryFn: async () => unwrapOrNull(await api.GET('/niches/{niche_id}/analysis/latest', path(nicheId))),
  })
}

export function useNicheStats(nicheId: string) {
  return useQuery({
    queryKey: ['insights', nicheId, 'stats'],
    queryFn: async () => unwrap(await api.GET('/niches/{niche_id}/stats', path(nicheId))),
  })
}

export function useCategories(nicheId: string) {
  return useQuery({
    queryKey: ['insights', nicheId, 'categories'],
    queryFn: async () => unwrapOrNull(await api.GET('/niches/{niche_id}/categories', path(nicheId))),
  })
}

export function useThemes(nicheId: string) {
  return useQuery({
    queryKey: ['insights', nicheId, 'themes'],
    queryFn: async () => unwrapOrNull(await api.GET('/niches/{niche_id}/themes', path(nicheId))),
  })
}

export function useTrends(nicheId: string, label: string, bucket: Bucket) {
  return useQuery({
    queryKey: ['insights', nicheId, 'trends', label, bucket],
    queryFn: async () =>
      unwrapOrNull(
        await api.GET('/niches/{niche_id}/trends', {
          params: { path: { niche_id: nicheId }, query: { label, bucket } },
        }),
      ),
    placeholderData: keepPreviousData, // hold the previous chart while the next one loads
  })
}

export function usePainPointPosts(nicheId: string, label: string) {
  return useInfiniteQuery({
    queryKey: ['insights', nicheId, 'posts', label],
    initialPageParam: undefined as string | undefined,
    queryFn: async ({ pageParam }) =>
      unwrap(
        await api.GET('/niches/{niche_id}/pain-points/{label}/posts', {
          params: { path: { niche_id: nicheId, label }, query: { cursor: pageParam } },
        }),
      ),
    getNextPageParam: (last) => last.next_cursor ?? undefined,
  })
}
