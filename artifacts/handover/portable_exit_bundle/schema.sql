CREATE TABLE clean_enquiries (
            enquiry_id TEXT PRIMARY KEY,
            account_key TEXT NOT NULL,
            cohort TEXT,
            source TEXT,
            t0_time TEXT NOT NULL,
            extraction_time TEXT NOT NULL,
            product_family TEXT NOT NULL,
            project_ref_code TEXT,
            spec_completeness TEXT,
            is_urgent_replacement TEXT,
            contract_due_date TEXT,
            workflow_state TEXT,
            industry_at_t0 TEXT,
            enquiry_channel_at_t0 TEXT,
            region_at_t0 TEXT,
            account_age_days_at_t0 INTEGER,
            prior_purchase_count_at_t0 INTEGER,
            estimated_value_band_at_t0 TEXT,
            feature_event_time TEXT,
            feature_available_at TEXT
        );

CREATE TABLE raw_outcomes (
            enquiry_id TEXT PRIMARY KEY,
            event_type TEXT,
            event_time TEXT,
            recorded_at TEXT,
            qualification_evidence TEXT,
            business_need_confirmed TEXT,
            product_fit_confirmed TEXT,
            agreed_next_step_confirmed TEXT,
            observer_coverage TEXT,
            observation_window_days INTEGER,
            maturity_state TEXT,
            label TEXT,
            correction_status TEXT,
            cohort TEXT
        );

CREATE TABLE merge_audit_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            canonical_enquiry_id TEXT NOT NULL,
            merged_enquiry_id TEXT NOT NULL,
            surviving_enquiry_id TEXT,
            duplicate_enquiry_id TEXT,
            account_key TEXT NOT NULL,
            product_family TEXT NOT NULL,
            project_ref_code TEXT,
            canonical_channel TEXT,
            merged_channel TEXT,
            canonical_t0_time TEXT NOT NULL,
            merged_t0_time TEXT NOT NULL,
            merged_at TEXT NOT NULL,
            merge_reason TEXT
        );

CREATE TABLE blocked_accounts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            enquiry_id TEXT,
            account_key TEXT,
            reason TEXT,
            blocked_at TEXT NOT NULL,
            created_by TEXT DEFAULT 'PO_OPERATOR'
        );

CREATE TABLE deletion_withdrawal_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            enquiry_id TEXT,
            account_key TEXT,
            reason TEXT NOT NULL,
            requested_by TEXT NOT NULL DEFAULT 'DATA_STEWARD',
            requested_at TEXT NOT NULL,
            replayed_at TEXT
        );

CREATE TABLE staff_review_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            enquiry_id TEXT NOT NULL,
            decision_type TEXT NOT NULL,
            contact_permission_verified INTEGER NOT NULL DEFAULT 0,
            contact_attempted INTEGER NOT NULL DEFAULT 0,
            review_completed INTEGER NOT NULL DEFAULT 0,
            next_step_note TEXT,
            reviewed_by TEXT,
            reviewed_at TEXT NOT NULL
        );

CREATE TABLE staff_override_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            enquiry_id TEXT NOT NULL,
            override_reason_code TEXT NOT NULL,
            justification TEXT NOT NULL,
            overridden_by TEXT,
            overridden_at TEXT NOT NULL
        );

CREATE TABLE shadow_score_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            enquiry_id TEXT NOT NULL,
            shadow_score REAL NOT NULL,
            model_version TEXT NOT NULL,
            scoring_mode TEXT NOT NULL DEFAULT 'SHADOW_ONLY',
            serving_mode_locked TEXT NOT NULL DEFAULT 'RULES_BASELINE',
            is_visible_to_staff INTEGER NOT NULL DEFAULT 0,
            scored_at TEXT NOT NULL
        );

CREATE TABLE recovery_audit_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            drill_id TEXT NOT NULL,
            backup_file TEXT NOT NULL,
            target_db TEXT NOT NULL,
            sha256_verified TEXT NOT NULL,
            replayed_blocks INTEGER NOT NULL DEFAULT 0,
            replayed_deletions INTEGER NOT NULL DEFAULT 0,
            rto_elapsed_seconds REAL NOT NULL,
            rpo_hours_estimate REAL NOT NULL,
            rto_passed INTEGER NOT NULL,
            rpo_passed INTEGER NOT NULL,
            api_locked_during_restore INTEGER NOT NULL DEFAULT 1,
            triggered_by TEXT NOT NULL,
            executed_at TEXT NOT NULL,
            status TEXT NOT NULL,
            sec07_limitation_note TEXT NOT NULL
        );
