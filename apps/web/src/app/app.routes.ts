/** The app's pages. A Vue and a Cockpit are the same thing to the code: a layout of widgets (one, or many). */
import type { Routes } from '@angular/router';
import { PageComponent } from './page.component';

export const routes: Routes = [
  { path: 'vue/:id', component: PageComponent },
  { path: 'cockpit/:id', component: PageComponent },
  { path: '', pathMatch: 'full', redirectTo: 'vue/pnl-desk' },
];
