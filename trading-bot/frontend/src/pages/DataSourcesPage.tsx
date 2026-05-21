import React from 'react'
import { DataSourcePanel } from '@/components/DataSourcePanel'

export const DataSourcesPage: React.FC = () => (
  <div>
    <h2 style={{ marginTop: 0, marginBottom: 24 }}>Data Sources & Execution Brokers</h2>
    <DataSourcePanel />
  </div>
)
