export interface Company {
  name: string;
  vatId: string;
}

export interface Customer {
  id: string;
  name: string;
  email: string;
  company: Company;
}

export interface CustomerRow {
  id: string;
  name: string;
  email: string;
  company_name: string | null;
  company_vat_id: string | null;
}
