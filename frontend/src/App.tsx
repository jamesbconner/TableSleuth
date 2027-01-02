import { MutationCache, QueryCache, QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { lazy } from 'react'
import { BrowserRouter, Navigate, Route, Routes } from 'react-router'
import { ErrorBoundary } from '@/components/ErrorBoundary'
import { Layout } from '@/components/Layout'
import { SignedIn } from '@/components/SignedIn'
import { forgetIfSignedOut } from '@/hooks/useSession'
import { ThemeProvider } from '@/stores/theme'

// Loaded per route, so each page ships in its own chunk.
const Dashboard = lazy(() => import('@/pages/Dashboard'))
const Findings = lazy(() => import('@/pages/Findings'))
const Settings = lazy(() => import('@/pages/Settings'))
const Status = lazy(() => import('@/pages/Status'))
const Tables = lazy(() => import('@/pages/Tables'))
const AddTable = lazy(() => import('@/pages/AddTable'))
const TableDetail = lazy(() => import('@/pages/TableDetail'))
const ParquetFiles = lazy(() => import('@/pages/ParquetFiles'))
const Sql = lazy(() => import('@/pages/Sql'))
const Tasks = lazy(() => import('@/pages/Tasks'))

const queryClient: QueryClient = new QueryClient({
  queryCache: new QueryCache({ onError: (error) => forgetIfSignedOut(queryClient, error) }),
  mutationCache: new MutationCache({ onError: (error) => forgetIfSignedOut(queryClient, error) }),
  defaultOptions: { queries: { staleTime: 30_000, retry: 1 } },
})

export default function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <ThemeProvider>
        <BrowserRouter>
          <ErrorBoundary>
            <Routes>
              <Route
                element={
                  <SignedIn>
                    <Layout />
                  </SignedIn>
                }
              >
                <Route path="/" element={<Dashboard />} />
                <Route path="/findings" element={<Findings />} />
                <Route path="/tables" element={<Tables />} />
                <Route path="/tables/add" element={<AddTable />} />
                <Route path="/tables/:id/:section?" element={<TableDetail />} />
                <Route path="/parquet" element={<ParquetFiles />} />
                <Route path="/sql" element={<Sql />} />
                <Route path="/tasks" element={<Tasks />} />
                <Route path="/status" element={<Status />} />
                <Route path="/settings" element={<Settings />} />
                <Route path="*" element={<Navigate to="/" replace />} />
              </Route>
            </Routes>
          </ErrorBoundary>
        </BrowserRouter>
      </ThemeProvider>
    </QueryClientProvider>
  )
}
