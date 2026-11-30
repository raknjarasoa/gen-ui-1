import { bootstrapApplication } from '@angular/platform-browser';
import {
  CellStyleModule,
  ClientSideRowModelModule,
  CsvExportModule,
  ModuleRegistry,
  NumberFilterModule,
  RowSelectionModule,
  TextFilterModule,
  ValidationModule,
} from 'ag-grid-community';
import { LicenseManager, RowGroupingModule } from 'ag-grid-enterprise';
import { App } from './app/app';
import { appConfig } from './app/app.config';

// AG Grid: only the modules we use (row grouping is Enterprise). Without a key it works with a watermark.
declare const AG_GRID_LICENSE_KEY: string;
ModuleRegistry.registerModules([
  ClientSideRowModelModule,
  RowGroupingModule,
  RowSelectionModule,
  TextFilterModule,
  NumberFilterModule,
  CellStyleModule,
  CsvExportModule,
  ...(ngDevMode ? [ValidationModule] : []), // readable errors in dev only
]);
LicenseManager.setLicenseKey(AG_GRID_LICENSE_KEY);

bootstrapApplication(App, appConfig).catch((err) => console.error(err));
