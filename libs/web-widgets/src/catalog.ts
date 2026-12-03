import { BasicCatalog } from '@a2ui/angular/v0_9';
import {
  KpiApi,
  KpiComponent,
  PnlChartApi,
  PnlChartComponent,
  PnlGridApi,
  PnlGridComponent,
  WaterfallApi,
  WaterfallComponent,
} from './components';

/** Must equal CATALOG_ID in libs/contracts (Python): the agent names it in createSurface. */
export const PNL_CATALOG_ID = 'https://generative-ui.local/catalogs/pnl/v1';

/**
 * The catalog = the whitelist of components an agent may display: the A2UI basic catalog
 * (Column, Text...) plus our four PnL components. Anything else is rejected by the renderer.
 */
export function createPnlCatalog(): BasicCatalog {
  return new BasicCatalog({
    id: PNL_CATALOG_ID,
    extraComponents: [
      { ...KpiApi, component: KpiComponent },
      { ...PnlChartApi, component: PnlChartComponent },
      { ...PnlGridApi, component: PnlGridComponent },
      { ...WaterfallApi, component: WaterfallComponent },
    ],
  });
}
