export interface paths {
    "/health": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Liveness probe */
        get: operations["liveness_health_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/health": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Readiness probe (checks the database) */
        get: operations["readiness_api_v1_health_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/auth/register": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Create an account
         * @description Always 202 ``verification_sent``: a new address gets a verification link, a registered
         *     (or sanctioned) one an "already registered" email. No session is issued.
         */
        post: operations["register_api_v1_auth_register_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/auth/verify-email": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Confirm my email and sign in
         * @description Consume a verification link (single use), mark the email verified and sign in.
         */
        post: operations["verify_email_api_v1_auth_verify_email_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/auth/resend-verification": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Resend the verification email
         * @description Send a fresh verification link (earlier links stop working).
         */
        post: operations["resend_verification_api_v1_auth_resend_verification_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/auth/login": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Sign in
         * @description Sign in with email and password; every sign-in creates a new session.
         */
        post: operations["login_api_v1_auth_login_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/auth/logout": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Sign out
         * @description Revoke the current session and clear the auth cookies.
         */
        post: operations["logout_api_v1_auth_logout_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/auth/me": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Get my account
         * @description The signed-in account, its memberships, and a refreshed CSRF cookie.
         */
        get: operations["me_api_v1_auth_me_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/auth/forgot-password": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Request a password reset email
         * @description Always 202: a reset link is emailed only if the account exists.
         */
        post: operations["forgot_password_api_v1_auth_forgot_password_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/auth/reset-password": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Set a new password with a reset link
         * @description Consume a reset link, set the password and sign out every session.
         */
        post: operations["reset_password_api_v1_auth_reset_password_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/auth/change-password": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Change my password
         * @description Requires the current password; signs out all other sessions.
         */
        post: operations["change_password_api_v1_auth_change_password_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/auth/change-email": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Start changing my sign-in email
         * @description Emails a confirmation link to the new address and a notice to the current one.
         */
        post: operations["change_email_api_v1_auth_change_email_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/auth/confirm-email-change": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Confirm my new sign-in email
         * @description Consume an email-change link and switch the account's address.
         */
        post: operations["confirm_email_change_api_v1_auth_confirm_email_change_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/auth/reauth": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Confirm my password for sensitive actions
         * @description Marks the current session as recently re-authenticated.
         */
        post: operations["reauth_api_v1_auth_reauth_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/auth/sessions": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * List my active sessions
         * @description Live sessions of the signed-in account; ``current`` marks this browser's.
         */
        get: operations["list_sessions_api_v1_auth_sessions_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/auth/sessions/{session_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post?: never;
        /**
         * Sign out one of my sessions
         * @description Revoke one of your own sessions (404 for anyone else's).
         */
        delete: operations["revoke_my_session_api_v1_auth_sessions__session_id__delete"];
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/users/me/delete": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Delete my account
         * @description Permanently delete the account (password required). Staff must be demoted first.
         */
        post: operations["delete_my_account_api_v1_users_me_delete_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/majors": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Search majors
         * @description Paged majors; ``q`` matches anywhere in the name, best matches first.
         */
        get: operations["list_majors_api_v1_majors_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/interests": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * List interests by category
         * @description The curated interest list, grouped by category.
         */
        get: operations["list_interests_api_v1_interests_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/skills": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Search skills
         * @description Curated skills and skills used by several members (plus the viewer's own).
         */
        get: operations["list_skills_api_v1_skills_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/courses": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Search courses
         * @description ``q`` matches a course code prefix ("cs3345", "CS 33") or the title. Only approved
         *     courses, plus the viewer's own submissions awaiting review.
         */
        get: operations["list_courses_api_v1_courses_get"];
        put?: never;
        /**
         * Submit a missing course
         * @description Requires an enrolled or alumni affiliation with the university. New courses stay hidden
         *     from others until a moderator approves them; an existing course is returned with 200.
         */
        post: operations["create_course_api_v1_courses_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/courses/{course_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Get a course
         * @description Course detail with its question count and (when at least 5) student count.
         */
        get: operations["get_course_api_v1_courses__course_id__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/email-domains/check": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Check whether an email is institutional
         * @description Registration hint: suggest a personal address when this one belongs to a university.
         */
        get: operations["check_email_domain_api_v1_email_domains_check_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/universities": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Search universities
         * @description Active universities. ``q`` matches partial names, short names and aliases ("dal" finds
         *     Dallas) and full-text terms; ``relevance`` falls back to name order without ``q``. ``state``
         *     takes a postal code or a name. ``level`` and ``control`` match official (IPEDS) attributes
         *     only, so records without them are left out when either is set.
         */
        get: operations["search_universities_api_v1_universities_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/universities/suggestions": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Suggest a missing university
         * @description Creates a pending university for admin review; the suggester can add an affiliation
         *     with it right away. Nobody else sees it until it is approved.
         */
        post: operations["suggest_university_api_v1_universities_suggestions_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/saved/universities": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * List my saved universities
         * @description Most recently saved first. Universities deactivated since are left out.
         */
        get: operations["list_saved_universities_api_v1_saved_universities_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/universities/{university_id}/courses": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * List a university's courses
         * @description Approved courses (plus the viewer's own pending submissions) with question counts and
         *     student counts (null when fewer than 5).
         */
        get: operations["list_university_courses_api_v1_universities__university_id__courses_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/universities/{university_id}/programs": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Official programs the university reported to IPEDS
         * @description Published programs from IPEDS Completions: awards reported for one award year, by CIP
         *     2020 program and award level. Not a statement that a program admits students now.
         */
        get: operations["list_university_programs_api_v1_universities__university_id__programs_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/universities/{university_id}/save": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Save a university
         * @description Idempotent.
         */
        post: operations["save_university_api_v1_universities__university_id__save_post"];
        /**
         * Unsave a university
         * @description Idempotent.
         */
        delete: operations["unsave_university_api_v1_universities__university_id__save_delete"];
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/universities/{slug}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Get a university
         * @description Detail with majors, counts, and (when signed in) ``is_saved`` and the viewer's own
         *     affiliation. ``data_source`` tells the UI to label demo data.
         */
        get: operations["get_university_api_v1_universities__slug__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/memberships": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * List my university affiliations
         * @description Primary first, then by relationship.
         */
        get: operations["list_memberships_api_v1_memberships_get"];
        put?: never;
        /**
         * Add a university affiliation
         * @description The first affiliation becomes primary. A pending (suggested) university is allowed
         *     only for its suggester.
         */
        post: operations["create_membership_api_v1_memberships_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/memberships/{membership_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post?: never;
        /**
         * Remove one of my affiliations
         * @description Promotes the best remaining affiliation to primary if this one was primary.
         */
        delete: operations["delete_membership_api_v1_memberships__membership_id__delete"];
        options?: never;
        head?: never;
        /**
         * Update one of my affiliations
         * @description Partial update; ``university_id`` is immutable. ``is_primary: true`` switches the
         *     primary affiliation. Changing the relationship keeps verification evidence.
         */
        patch: operations["update_membership_api_v1_memberships__membership_id__patch"];
        trace?: never;
    };
    "/api/v1/memberships/{membership_id}/verify-email": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Email a verification code to my university address
         * @description The address must belong to one of the university's accepted domains. Earlier pending
         *     requests for this affiliation are superseded.
         */
        post: operations["start_verification_api_v1_memberships__membership_id__verify_email_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/verifications/{verification_id}/delivery": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Where my verification code email is
         * @description Only for the member who asked for it (anyone else: 404). Coarse and neutral: it never
         *     says why an address couldn't be reached (D4e-5).
         */
        get: operations["verification_delivery_api_v1_verifications__verification_id__delivery_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/verifications/confirm": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Confirm my university email
         * @description Confirm with the emailed link ``token``, or ``verification_id`` + ``code`` (at most 5
         *     attempts per code).
         */
        post: operations["confirm_verification_api_v1_verifications_confirm_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/domain-requests": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Ask UniBridge to review my school's email domain
         * @description The domain only (never an address). Needs an affiliation with the institution, verified
         *     or not. Always ``202 {"status": "received"}``, whatever the domain's review state; it never
         *     grants verification. Rate-limited per member and per network.
         */
        post: operations["request_domain_review_api_v1_domain_requests_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/verification/availability": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Whether school-email verification is available right now
         * @description Lets the app say "paused" up front instead of after the member types an address.
         */
        get: operations["verification_availability_api_v1_verification_availability_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/profiles/me": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Get my full profile
         * @description Everything about me, including private data and a completion checklist.
         */
        get: operations["get_my_profile_api_v1_profiles_me_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        /** Update my profile */
        patch: operations["update_my_profile_api_v1_profiles_me_patch"];
        trace?: never;
    };
    "/api/v1/profiles/me/interests": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        /** Replace my interests */
        put: operations["replace_my_interests_api_v1_profiles_me_interests_put"];
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/profiles/me/skills": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        /**
         * Replace my skills
         * @description Unknown names create non-curated skills (rate-limited).
         */
        put: operations["replace_my_skills_api_v1_profiles_me_skills_put"];
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/profiles/me/courses": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * List my courses
         * @description My courses with ``peer_count`` (other discoverable members listing them; null below 5).
         */
        get: operations["list_my_courses_api_v1_profiles_me_courses_get"];
        /** Replace my courses */
        put: operations["replace_my_courses_api_v1_profiles_me_courses_put"];
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/profiles/me/intended-majors": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        /** Replace my intended majors */
        put: operations["replace_my_intended_majors_api_v1_profiles_me_intended_majors_put"];
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/profiles/{user_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * View a member's profile
         * @description 404 when the profile doesn't exist or isn't visible to you.
         */
        get: operations["get_profile_api_v1_profiles__user_id__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/profiles/{user_id}/save": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Save a profile */
        post: operations["save_profile_api_v1_profiles__user_id__save_post"];
        /** Remove a saved profile */
        delete: operations["unsave_profile_api_v1_profiles__user_id__save_delete"];
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/saved/profiles": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * List saved profiles
         * @description Newest first. Profiles that are no longer visible to you are left out.
         */
        get: operations["list_saved_profiles_api_v1_saved_profiles_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/preferences": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Get my preferences */
        get: operations["get_preferences_api_v1_preferences_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        /** Update my preferences */
        patch: operations["update_preferences_api_v1_preferences_patch"];
        trace?: never;
    };
    "/api/v1/onboarding/complete": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Complete onboarding
         * @description All onboarding steps in one transaction; returns the full own profile.
         */
        post: operations["complete_onboarding_api_v1_onboarding_complete_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/students/search": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Search students
         * @description Discoverable members, scored and explained. All membership filters apply to the same
         *     public membership. The offset is capped (people endpoints).
         */
        get: operations["search_students_api_v1_students_search_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/students/recommendations": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Recommended students
         * @description Members accepting requests that you aren't connected to (or pending with), best first.
         *     ``university_id`` wins over ``scope``; without either, recommendations are overall.
         */
        get: operations["recommended_students_api_v1_students_recommendations_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/universities/{university_id}/students": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Students at a university
         * @description Members with a public membership at this university (verified ones by default).
         */
        get: operations["university_students_api_v1_universities__university_id__students_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/courses/{course_id}/students": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Students who took a course
         * @description Members who completed or are taking this course and show their courses to you.
         */
        get: operations["course_students_api_v1_courses__course_id__students_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/connections/requests": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * List my connection requests
         * @description ``incoming`` = requests sent to me; ``outgoing`` = requests I sent. Newest first.
         */
        get: operations["list_connection_requests_api_v1_connections_requests_get"];
        put?: never;
        /**
         * Send a connection request
         * @description Uses the same rules as ``can_request`` on cards and profiles. Members you can't see get
         *     a generic 404; other refusals are 409 with the ``cannot_request_reason`` as the code
         *     (``request_pending``, ``reverse_request_pending``, ``already_connected``, ``cooldown``…).
         */
        post: operations["send_connection_request_api_v1_connections_requests_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/connections/requests/{request_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        /**
         * Accept, decline or cancel a connection request
         * @description ``accept``/``decline``: the recipient; ``cancel``: the sender. 409
         *     ``request_not_pending`` once the request was answered or canceled. Accepting needs a
         *     verified email (like every social write); declining and canceling don't.
         */
        patch: operations["update_connection_request_api_v1_connections_requests__request_id__patch"];
        trace?: never;
    };
    "/api/v1/connections": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** List my connections */
        get: operations["list_connections_api_v1_connections_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/connections/status/{user_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Get my connection status with a member
         * @description Same answer for missing, hidden and blocked members (``none`` / ``unavailable``).
         */
        get: operations["get_connection_status_api_v1_connections_status__user_id__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/connections/{connection_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post?: never;
        /**
         * Remove a connection
         * @description Either member can remove it; the other member isn't notified. 404 if it isn't yours
         *     (or was already removed).
         */
        delete: operations["remove_connection_api_v1_connections__connection_id__delete"];
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/conversations": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * List my conversations
         * @description Conversations with at least one message, most recent first (cursor-paged).
         */
        get: operations["list_conversations_api_v1_conversations_get"];
        put?: never;
        /**
         * Open a conversation with a connection
         * @description Returns the pair's conversation, creating it if needed (never a second one). Members you
         *     can't reach → 404 (same as a private profile); not connected → 409 ``not_connected``.
         */
        post: operations["open_conversation_api_v1_conversations_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/conversations/unread-count": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Unread message counts */
        get: operations["unread_count_api_v1_conversations_unread_count_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/conversations/{conversation_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Get a conversation */
        get: operations["get_conversation_api_v1_conversations__conversation_id__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/conversations/{conversation_id}/messages": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * List messages
         * @description Oldest first within the page. No cursor: the latest messages. ``before_seq``: older
         *     history. ``after_seq``: messages since (polling and catching up after reconnecting).
         */
        get: operations["list_messages_api_v1_conversations__conversation_id__messages_get"];
        put?: never;
        /**
         * Send a message
         * @description 201 once stored. Resending the same ``client_message_id`` returns the stored message
         *     with 200 (no duplicate, no second notification). Refusals: 409 ``not_connected`` or
         *     ``unavailable``; rate-limited (20 a minute, 120 an hour).
         */
        post: operations["send_message_api_v1_conversations__conversation_id__messages_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/conversations/{conversation_id}/read": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Mark a conversation read
         * @description Moves your own read position up to ``up_to_seq`` (monotonic, capped at the last
         *     message) and clears the conversation's notification once nothing is unread.
         */
        post: operations["mark_read_api_v1_conversations__conversation_id__read_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/questions": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * List and search questions
         * @description Public. ``sort``: ``newest`` (default), ``activity``, ``helpful``, ``answers``, or
         *     ``relevant`` (the default with ``q``). ``mine`` needs a session and includes your
         *     questions that moderators hid (marked by ``status``).
         */
        get: operations["list_questions_api_v1_questions_get"];
        put?: never;
        /**
         * Ask a question
         * @description About a real, active university (you don't need to attend it). The same title again
         *     within 10 minutes is refused (409 ``duplicate_question``, with its id).
         */
        post: operations["create_question_api_v1_questions_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/questions/{question_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Get a question
         * @description Public. Hidden, removed or deleted questions are 404 (authors still see their own hidden
         *     ones). Includes the first answers; more via ``GET /questions/{id}/answers``.
         */
        get: operations["get_question_api_v1_questions__question_id__get"];
        put?: never;
        post?: never;
        /**
         * Delete my question
         * @description Author only. Soft delete: the question and its answers disappear everywhere.
         */
        delete: operations["delete_question_api_v1_questions__question_id__delete"];
        options?: never;
        head?: never;
        /**
         * Edit my question
         * @description Author only (403 ``not_author``). Not while hidden by moderators (409
         *     ``content_moderated``). Sets ``edited_at``.
         */
        patch: operations["update_question_api_v1_questions__question_id__patch"];
        trace?: never;
    };
    "/api/v1/questions/{question_id}/answers": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * List answers
         * @description Public. Accepted first, then most helpful, then oldest.
         */
        get: operations["list_answers_api_v1_questions__question_id__answers_get"];
        put?: never;
        /**
         * Answer a question
         * @description Notifies the asker (coalesced per question; email at most every 6 h, if enabled). The same
         *     answer again within 10 minutes is refused (409 ``duplicate_answer``).
         */
        post: operations["create_answer_api_v1_questions__question_id__answers_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/answers/{answer_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post?: never;
        /**
         * Delete my answer
         * @description Author only. Soft delete; an accepted answer stops being accepted.
         */
        delete: operations["delete_answer_api_v1_answers__answer_id__delete"];
        options?: never;
        head?: never;
        /** Edit my answer */
        patch: operations["update_answer_api_v1_answers__answer_id__patch"];
        trace?: never;
    };
    "/api/v1/answers/{answer_id}/vote": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Vote an answer helpful
         * @description Idempotent: one vote per member per answer. Not on your own answer (400
         *     ``cannot_vote_own_answer``).
         */
        post: operations["vote_api_v1_answers__answer_id__vote_post"];
        /**
         * Remove my vote
         * @description Idempotent.
         */
        delete: operations["unvote_api_v1_answers__answer_id__vote_delete"];
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/answers/{answer_id}/accept": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Accept an answer
         * @description The question's author only (403 ``not_question_author``); not your own answer. Replaces
         *     any previously accepted answer atomically. Notifies the answer's author (in-app).
         */
        post: operations["accept_api_v1_answers__answer_id__accept_post"];
        /** Clear the accepted answer */
        delete: operations["unaccept_api_v1_answers__answer_id__accept_delete"];
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/questions/{question_id}/save": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Save a question
         * @description Idempotent.
         */
        post: operations["save_question_api_v1_questions__question_id__save_post"];
        /**
         * Unsave a question
         * @description Idempotent.
         */
        delete: operations["unsave_question_api_v1_questions__question_id__save_delete"];
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/saved/questions": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * List my saved questions
         * @description Most recently saved first. Questions no longer visible to you are left out.
         */
        get: operations["list_saved_questions_api_v1_saved_questions_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/profiles/{user_id}/contributions": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * A member's public Q&A contributions
         * @description Only for profiles you may open (the same 404 otherwise). Counts and recent posts you
         *     can see; no private affiliations (academic context only where the author shared it).
         */
        get: operations["contributions_api_v1_profiles__user_id__contributions_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/notifications": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * List my notifications
         * @description Newest first. Pass the previous page's ``next_cursor`` to load older notifications.
         */
        get: operations["list_notifications_api_v1_notifications_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/notifications/unread-count": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Count my unread notifications */
        get: operations["get_unread_count_api_v1_notifications_unread_count_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/notifications/{notification_id}/read": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        /**
         * Mark a notification as read
         * @description Idempotent. Another member's notification is a 404.
         */
        patch: operations["mark_notification_read_api_v1_notifications__notification_id__read_patch"];
        trace?: never;
    };
    "/api/v1/notifications/read-all": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Mark all my notifications as read */
        post: operations["mark_all_notifications_read_api_v1_notifications_read_all_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/blocks": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * List members I blocked
         * @description Only your own blocks. Nobody can find out who blocked them.
         */
        get: operations["list_blocks_api_v1_blocks_get"];
        put?: never;
        /**
         * Block a member
         * @description Idempotent. Hides you from each other and ends requests, the connection, saved profiles
         *     and notifications between you, in one transaction. The member isn't notified. Open to any
         *     signed-in member (also unverified or restricted ones): it only ever reduces contact.
         */
        post: operations["block_member_api_v1_blocks_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/blocks/{user_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post?: never;
        /**
         * Unblock a member
         * @description Idempotent. Nothing that blocking ended comes back.
         */
        delete: operations["unblock_member_api_v1_blocks__user_id__delete"];
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/reports": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Report a member or messages
         * @description Needs a verified email (restricted members may still report). One active report per
         *     target (409 ``report_already_open``). The reported member is never told. Message reports
         *     (``target_type=conversation``) need ``message_ids`` from the other member and
         *     ``share_messages=true``; anyone who isn't a participant gets 404.
         */
        post: operations["submit_report_api_v1_reports_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/staff/sign-in/options": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Start a staff passkey sign-in */
        post: operations["sign_in_options_api_v1_staff_sign_in_options_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/staff/sign-in/verify": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Finish a staff passkey sign-in */
        post: operations["sign_in_verify_api_v1_staff_sign_in_verify_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/staff/step-up/options": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Start a passkey step-up */
        post: operations["step_up_options_api_v1_staff_step_up_options_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/staff/step-up/verify": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Finish a passkey step-up */
        post: operations["step_up_verify_api_v1_staff_step_up_verify_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/staff/enroll/options": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Start adding a staff passkey (one-time token) */
        post: operations["enroll_options_api_v1_staff_enroll_options_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/staff/enroll/verify": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Finish adding a passkey */
        post: operations["enroll_verify_api_v1_staff_enroll_verify_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/staff/me": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** The signed-in staff member */
        get: operations["staff_me_api_v1_staff_me_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/staff/sign-out": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Sign out of staff */
        post: operations["sign_out_api_v1_staff_sign_out_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/staff/passkeys/{passkey_id}/revoke": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Revoke a passkey (yours, or anyone's as an administrator; needs a fresh step-up) */
        post: operations["revoke_passkey_api_v1_staff_passkeys__passkey_id__revoke_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/admin/overview": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Moderation overview */
        get: operations["get_overview_api_v1_admin_overview_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/admin/reports": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * List reports
         * @description Moderators don't see reports about staff accounts (admins do).
         */
        get: operations["list_reports_api_v1_admin_reports_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/admin/reports/{report_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Get a report
         * @description Reporter, evidence snapshot, notes and the account's history. Every view is audited.
         */
        get: operations["get_report_api_v1_admin_reports__report_id__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        /** Start or stop reviewing a report */
        patch: operations["update_report_status_api_v1_admin_reports__report_id__patch"];
        trace?: never;
    };
    "/api/v1/admin/reports/{report_id}/evidence": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Read a message report's messages
         * @description Admins only, with a stated reason that goes into the audit log (D30). Only the messages
         *     the reporter chose to share; never the rest of the conversation.
         */
        post: operations["view_message_evidence_api_v1_admin_reports__report_id__evidence_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/admin/content/{content_type}/{content_id}/actions": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Hide, remove or restore a question or answer
         * @description Not your own posts; only admins act on staff members' posts. ``no_change`` 409 when the
         *     post is already in that state. Hiding or removing an accepted answer clears the acceptance.
         *     Audited (``content.hide`` / ``content.remove`` / ``content.restore``); the author gets a
         *     generic in-app notice.
         */
        post: operations["moderate_content_api_v1_admin_content__content_type___content_id__actions_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/admin/courses/pending": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Member-submitted courses waiting for review */
        get: operations["list_pending_courses_api_v1_admin_courses_pending_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/admin/courses/{course_id}/approve": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Approve a member-submitted course
         * @description Visible to everyone at that university, still labelled member-submitted. Audited.
         */
        post: operations["approve_course_api_v1_admin_courses__course_id__approve_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/admin/courses/{course_id}/reject": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Reject a member-submitted course
         * @description Hidden from everyone (members who listed it keep it on their own profile). Audited.
         */
        post: operations["reject_course_api_v1_admin_courses__course_id__reject_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/admin/reports/{report_id}/notes": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Add a note to a report
         * @description Notes are staff-only and can't be edited or deleted.
         */
        post: operations["add_report_note_api_v1_admin_reports__report_id__notes_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/admin/reports/{report_id}/decision": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Close a report with a decision
         * @description ``dismiss`` | ``no_action`` | ``warn`` | ``restrict`` | ``suspend`` (with
         *     ``duration_days``) | ``disable`` (admins). 409 ``report_closed`` if already decided.
         */
        post: operations["decide_report_api_v1_admin_reports__report_id__decision_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/admin/users": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Find member accounts
         * @description By name; admins can also look up an exact email. Emails are always shown masked.
         */
        get: operations["list_users_api_v1_admin_users_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/admin/users/{user_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Get a member account */
        get: operations["get_user_api_v1_admin_users__user_id__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/admin/users/{user_id}/actions": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Warn, restrict, suspend, disable or reinstate a member */
        post: operations["act_on_user_api_v1_admin_users__user_id__actions_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/admin/users/{user_id}/role": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        /**
         * Change a member's role
         * @description Admins only, with a password confirmed in the last few minutes (``POST /auth/reauth``).
         *     Nobody changes their own role; the last admin can't be demoted.
         */
        patch: operations["change_role_api_v1_admin_users__user_id__role_patch"];
        trace?: never;
    };
    "/api/v1/admin/moderation/actions": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Moderation history */
        get: operations["list_actions_api_v1_admin_moderation_actions_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/admin/audit-logs": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Audit log
         * @description Admins only. Append-only: no endpoint edits these rows, and the database rejects
         *     UPDATE and DELETE on them.
         */
        get: operations["list_audit_logs_api_v1_admin_audit_logs_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/admin/email-delivery": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Email delivery health (no addresses or content) */
        get: operations["email_delivery_health_api_v1_admin_email_delivery_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/admin/email-domains": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** List email domains */
        get: operations["list_email_domains_api_v1_admin_email_domains_get"];
        put?: never;
        /**
         * Add a candidate email domain
         * @description Adds (or returns the live record of) a ``discovered`` candidate. Never trusted.
         */
        post: operations["create_email_domain_api_v1_admin_email_domains_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/admin/email-domains/{domain_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Get an email domain */
        get: operations["get_email_domain_api_v1_admin_email_domains__domain_id__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/admin/email-domains/{domain_id}/impact": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Preview what revoking would suspend */
        get: operations["email_domain_impact_api_v1_admin_email_domains__domain_id__impact_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/admin/email-domains/{domain_id}/review": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Start reviewing a candidate */
        post: operations["start_domain_review_api_v1_admin_email_domains__domain_id__review_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/admin/email-domains/{domain_id}/evidence": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Add evidence (append-only) */
        post: operations["add_domain_evidence_api_v1_admin_email_domains__domain_id__evidence_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/admin/email-domains/{domain_id}/approve": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Approve a domain (step-up) */
        post: operations["approve_email_domain_api_v1_admin_email_domains__domain_id__approve_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/admin/email-domains/{domain_id}/reject": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Reject a domain (step-up) */
        post: operations["reject_email_domain_api_v1_admin_email_domains__domain_id__reject_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/admin/email-domains/{domain_id}/reopen": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Re-review a rejected domain (step-up) */
        post: operations["reopen_email_domain_api_v1_admin_email_domains__domain_id__reopen_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/admin/email-domains/{domain_id}/retire": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Retire a domain (step-up) */
        post: operations["retire_email_domain_api_v1_admin_email_domains__domain_id__retire_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/admin/email-domains/{domain_id}/revoke": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Revoke a domain (step-up)
         * @description Suspends every verification made through it, in the same transaction. Needs the exact
         *     domain name typed back and a current impact preview (D4b-2); the server checks both.
         */
        post: operations["revoke_email_domain_api_v1_admin_email_domains__domain_id__revoke_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/admin/email-domains/{domain_id}/subdomains": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Set subdomain policy (step-up) */
        post: operations["set_domain_subdomains_api_v1_admin_email_domains__domain_id__subdomains_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/admin/email-domains/{domain_id}/links": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Propose a link to an institution */
        post: operations["propose_domain_link_api_v1_admin_email_domains__domain_id__links_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/admin/email-domains/{domain_id}/links/{university_id}/approve": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Approve a link (step-up)
         * @description Needs evidence about this institution (or its group). Restores eligible historical
         *     verifications (D2-3) and reports how many need a fresh verification.
         */
        post: operations["approve_domain_link_api_v1_admin_email_domains__domain_id__links__university_id__approve_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/admin/email-domains/{domain_id}/links/{university_id}/remove": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** End a link normally (step-up) */
        post: operations["remove_domain_link_api_v1_admin_email_domains__domain_id__links__university_id__remove_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/admin/email-domains/{domain_id}/links/{university_id}/revoke": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Revoke a wrong link (step-up) */
        post: operations["revoke_domain_link_api_v1_admin_email_domains__domain_id__links__university_id__revoke_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/admin/email-domains/{domain_id}/reconsider": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Reconsider a revoked domain as a new record
         * @description D4c-2. Administrators only, after step-up, with a reason. Creates a new record under
         *     review (no evidence, no approved link) and keeps the revoked record and its history. Approval
         *     needs fresh qualifying evidence; suspended verifications are never restored by this.
         */
        post: operations["reconsider_email_domain_api_v1_admin_email_domains__domain_id__reconsider_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/admin/institutions": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Find institutions, including unpublished drafts (staff)
         * @description For linking domains to imported records before publication. The public directory never
         *     lists drafts; this staff-only search does, with minimal fields.
         */
        get: operations["search_staff_institutions_api_v1_admin_institutions_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/admin/domain-requests": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Domain requests by domain and institution */
        get: operations["list_domain_requests_api_v1_admin_domain_requests_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/admin/domain-requests/decide": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Decide the requests for a domain and institution */
        post: operations["decide_domain_requests_api_v1_admin_domain_requests_decide_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/admin/verification-reviews": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Suspended or pending verifications
         * @description ``restorable`` (D4d-6): only those whose domain and link are approved again. Each restore
         *     is still an individual, audited decision.
         */
        get: operations["list_verification_reviews_api_v1_admin_verification_reviews_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/admin/verification-reviews/{record_id}/restore": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Restore a suspended verification (step-up) */
        post: operations["restore_verification_record_api_v1_admin_verification_reviews__record_id__restore_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/admin/verification-reviews/{record_id}/clear": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Clear a suspended or pending verification (step-up) */
        post: operations["clear_verification_record_api_v1_admin_verification_reviews__record_id__clear_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/admin/institution-groups": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** IPEDS organizations */
        get: operations["list_institution_groups_api_v1_admin_institution_groups_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/admin/institution-groups/{group_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        /** Classify an organization */
        patch: operations["classify_institution_group_api_v1_admin_institution_groups__group_id__patch"];
        trace?: never;
    };
    "/api/v1/admin/verification-switch": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Whether new school-email verifications are stopped */
        get: operations["get_verification_switch_api_v1_admin_verification_switch_get"];
        put?: never;
        /**
         * Stop or resume new school-email verifications
         * @description Administrators only, after step-up. Stops new code requests and confirmations of pending
         *     codes; never touches existing verifications or staff review, revocation and suspension.
         */
        post: operations["set_verification_switch_api_v1_admin_verification_switch_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/admin/directory/imports": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** IPEDS import runs (dry runs and applied imports) */
        get: operations["list_imports_api_v1_admin_directory_imports_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/admin/directory/imports/{run_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** An import run and its report */
        get: operations["get_import_api_v1_admin_directory_imports__run_id__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/admin/directory/imports/dry-run": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Preview an IPEDS release (writes only the dry-run record)
         * @description The body is the official file itself (``HD<year>.zip`` or ``hd<year>.csv``). Nothing in
         *     the directory changes: review the report, then apply with the same file.
         */
        post: operations["dry_run_import_api_v1_admin_directory_imports_dry_run_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/admin/directory/imports/{run_id}/apply": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Apply a reviewed dry run in the background (same file; fresh passkey check)
         * @description Starts a job that applies exactly what the dry run reported: refused if the file, the
         *     release or the database changed since. New institutions arrive as unpublished drafts; email
         *     domains as unreviewed candidates. The same file is applied once. Poll the job.
         */
        post: operations["apply_import_api_v1_admin_directory_imports__run_id__apply_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/admin/directory/imports/{run_id}/rollback": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Roll back an applied import in the background (fresh passkey check)
         * @description Refused if anything the import changed was changed since. Never deletes an institution
         *     (they're withdrawn) or anything someone reviewed. Poll the job.
         */
        post: operations["rollback_import_api_v1_admin_directory_imports__run_id__rollback_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/admin/directory/jobs/{job_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** An apply or rollback job */
        get: operations["get_job_api_v1_admin_directory_jobs__job_id__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/admin/directory/imports/{run_id}/review": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** The import's validation sample and the reviewers' decisions */
        get: operations["get_review_api_v1_admin_directory_imports__run_id__review_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/admin/directory/imports/{run_id}/review/{unitid}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        /**
         * Record a reviewer decision about one sampled institution (fresh passkey check)
         * @description ``accept``: checked against an authoritative source. ``hold``: unresolved; the institution
         *     is placed on hold (a note is required). Recorded in the authenticated administrator's name.
         */
        put: operations["decide_sample_api_v1_admin_directory_imports__run_id__review__unitid__put"];
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/admin/directory/imports/{run_id}/validate": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Validate the release once every sampled institution is decided (passkey check)
         * @description Refused until every sampled institution has a reviewer decision and every one decided as
         *     held is still on hold. This publishes nothing.
         */
        post: operations["validate_import_api_v1_admin_directory_imports__run_id__validate_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/admin/directory/imports/{run_id}/publication-preview": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** What publishing this import would do now */
        get: operations["preview_publication_api_v1_admin_directory_imports__run_id__publication_preview_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/admin/directory/imports/{run_id}/publish": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Publish an import's validated drafts (needs a fresh passkey check)
         * @description Publishes the open, validated drafts nobody held or withdrew, exactly as the preview with
         *     this token showed them; refused if anything that decides the publication changed since.
         */
        post: operations["publish_import_api_v1_admin_directory_imports__run_id__publish_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/admin/directory/institutions": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Institutions under review, with provenance, publication and holds
         * @description ``q`` matches a name or alias, or a UNITID exactly.
         */
        get: operations["list_directory_institutions_api_v1_admin_directory_institutions_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/admin/directory/institutions/{university_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** An institution under review */
        get: operations["get_directory_institution_api_v1_admin_directory_institutions__university_id__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/admin/directory/institutions/{university_id}/publish": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Publish an institution (needs a fresh passkey check) */
        post: operations["publish_institution_api_v1_admin_directory_institutions__university_id__publish_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/admin/directory/institutions/{university_id}/withdraw": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Unpublish an institution (needs a fresh passkey check)
         * @description Hidden from the directory; memberships, saves and history stay attached.
         */
        post: operations["withdraw_institution_api_v1_admin_directory_institutions__university_id__withdraw_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/admin/directory/institutions/{university_id}/hold": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Place an unpublished institution on hold (needs a fresh passkey check)
         * @description Nothing publishes a held institution, one at a time or with its import.
         */
        post: operations["hold_institution_api_v1_admin_directory_institutions__university_id__hold_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/admin/directory/institutions/{university_id}/release-hold": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Release a hold (needs a fresh passkey check; publishes nothing) */
        post: operations["release_institution_hold_api_v1_admin_directory_institutions__university_id__release_hold_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/admin/directory/program-imports": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Academic program import runs */
        get: operations["list_program_imports_api_v1_admin_directory_program_imports_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/admin/directory/program-imports/{run_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** A program import run */
        get: operations["get_program_import_api_v1_admin_directory_program_imports__run_id__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/admin/directory/program-imports/dry-run": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Preview a Completions release (writes only the dry-run record)
         * @description Upload the official ``C<year>_A.zip`` with its release name (``C2023_A``).
         */
        post: operations["program_dry_run_api_v1_admin_directory_program_imports_dry_run_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/admin/directory/program-imports/{run_id}/apply": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Apply a reviewed program dry run in the background (same file; passkey check)
         * @description Inserts the programs as unpublished drafts. Refused if the file, the release or the
         *     database changed since the dry run, or if the release was already applied. Poll the job.
         */
        post: operations["apply_program_import_api_v1_admin_directory_program_imports__run_id__apply_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/admin/directory/program-imports/{run_id}/rollback": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Delete an unpublished program import's drafts in the background (passkey check) */
        post: operations["rollback_program_import_api_v1_admin_directory_program_imports__run_id__rollback_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/admin/directory/program-imports/{run_id}/review": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** The program import's validation sample and the reviewers' decisions */
        get: operations["get_program_review_api_v1_admin_directory_program_imports__run_id__review_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/admin/directory/program-imports/{run_id}/review/{unitid}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        /** Record a decision about one sampled institution's programs (passkey check) */
        put: operations["decide_program_sample_api_v1_admin_directory_program_imports__run_id__review__unitid__put"];
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/admin/directory/program-imports/{run_id}/publication-preview": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** What publishing this program import would do now */
        get: operations["preview_program_publication_api_v1_admin_directory_program_imports__run_id__publication_preview_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/admin/directory/program-imports/{run_id}/publish": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Publish a reviewed program import (passkey check)
         * @description Publishes the drafts except held institutions, exactly as the preview with this token
         *     showed; withdraws the same institutions' programs from older releases.
         */
        post: operations["publish_program_import_api_v1_admin_directory_program_imports__run_id__publish_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/admin/directory/program-imports/{run_id}/withdraw": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Withdraw a published program import (kept, no longer shown; passkey check) */
        post: operations["withdraw_program_import_api_v1_admin_directory_program_imports__run_id__withdraw_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
}
export type webhooks = Record<string, never>;
export interface components {
    schemas: {
        /**
         * AcademicYear
         * @enum {string}
         */
        AcademicYear: "freshman" | "sophomore" | "junior" | "senior" | "graduate" | "doctoral" | "other";
        /** AcceptState */
        AcceptState: {
            /**
             * Question Id
             * Format: uuid
             */
            question_id: string;
            /** Accepted Answer Id */
            accepted_answer_id?: string | null;
        };
        /**
         * AcceptedResponse
         * @description Body of 202 responses. Identical whether or not an account exists (no enumeration).
         */
        AcceptedResponse: {
            /**
             * Status
             * @enum {string}
             */
            status: "verification_sent" | "already_verified" | "reset_requested" | "confirmation_sent";
        };
        /**
         * AffiliationBadge
         * @description A member's *public* relationship with one university, with verification evidence.
         *
         *     ``verified`` means the member confirmed access to an address at ``verified_domain`` on
         *     ``verified_at`` (for alumni, a past verification still counts; ``verification_current``
         *     says whether it is still within its validity window). Unverified relationships are
         *     self-reported. Verification is never an endorsement by the university.
         */
        AffiliationBadge: {
            /**
             * University Id
             * Format: uuid
             */
            university_id: string;
            /** University Name */
            university_name: string;
            /** University Short Name */
            university_short_name: string | null;
            /** University Slug */
            university_slug: string;
            relationship: components["schemas"]["MembershipRelationship"];
            /** Major Name */
            major_name?: string | null;
            /** Graduation Year */
            graduation_year?: number | null;
            /**
             * Is Transfer
             * @default false
             */
            is_transfer: boolean;
            /**
             * Verified
             * @default false
             */
            verified: boolean;
            /**
             * Verification Current
             * @default false
             */
            verification_current: boolean;
            /** Verified Domain */
            verified_domain?: string | null;
            /** Verified At */
            verified_at?: string | null;
            /** Verification Scope */
            verification_scope?: ("institution" | "shared") | null;
            /** Shared Group Name */
            shared_group_name?: string | null;
            /** Verification Basis */
            verification_basis?: ("current" | "historical") | null;
        };
        /** AnswerCreate */
        AnswerCreate: {
            /** Body */
            body: string;
            /** Share Academic Context */
            share_academic_context?: boolean | null;
        };
        /** AnswerOut */
        AnswerOut: {
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /**
             * Question Id
             * Format: uuid
             */
            question_id: string;
            /** Body */
            body: string;
            author?: components["schemas"]["PublicAuthor"] | null;
            /**
             * Share Academic Context
             * @default false
             */
            share_academic_context: boolean;
            /**
             * Is Accepted
             * @default false
             */
            is_accepted: boolean;
            /** Accepted At */
            accepted_at?: string | null;
            /**
             * Helpful Count
             * @default 0
             */
            helpful_count: number;
            /**
             * Created At
             * Format: date-time
             */
            created_at: string;
            /** Edited At */
            edited_at?: string | null;
            /** @default visible */
            status: components["schemas"]["ContentStatus"];
            viewer?: components["schemas"]["AnswerViewer"];
        };
        /**
         * AnswerSnippet
         * @description One of a member's answers, for their profile.
         */
        AnswerSnippet: {
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /**
             * Question Id
             * Format: uuid
             */
            question_id: string;
            /** Question Title */
            question_title: string;
            university?: components["schemas"]["UniversityRef"] | null;
            /** Excerpt */
            excerpt: string;
            /**
             * Is Accepted
             * @default false
             */
            is_accepted: boolean;
            /**
             * Helpful Count
             * @default 0
             */
            helpful_count: number;
            /**
             * Created At
             * Format: date-time
             */
            created_at: string;
        };
        /** AnswerUpdate */
        AnswerUpdate: {
            /** Body */
            body?: string | null;
            /** Share Academic Context */
            share_academic_context?: boolean | null;
        };
        /**
         * AnswerViewer
         * @description What you may do with this answer (the server checks again on every request).
         */
        AnswerViewer: {
            /**
             * Is Author
             * @default false
             */
            is_author: boolean;
            /**
             * Voted
             * @default false
             */
            voted: boolean;
            /**
             * Can Vote
             * @default false
             */
            can_vote: boolean;
            /**
             * Can Edit
             * @default false
             */
            can_edit: boolean;
            /**
             * Can Accept
             * @default false
             */
            can_accept: boolean;
        };
        /** BlockCreate */
        BlockCreate: {
            /**
             * User Id
             * Format: uuid
             */
            user_id: string;
        };
        /**
         * BlockOut
         * @description A member you blocked (shown to you unmasked: you chose to block them).
         */
        BlockOut: {
            user: components["schemas"]["UserSummary"];
            /**
             * Created At
             * Format: date-time
             */
            created_at: string;
        };
        /**
         * CannotRequestReason
         * @enum {string}
         */
        CannotRequestReason: "self" | "unavailable" | "already_connected" | "request_pending" | "reverse_request_pending" | "not_accepting_requests" | "cooldown" | "too_many_pending" | "try_later" | "verify_email" | "restricted";
        /**
         * CannotSendReason
         * @description Why you can't send in a conversation right now (``can_send = false``).
         * @enum {string}
         */
        CannotSendReason: "not_connected" | "unavailable" | "restricted";
        /** ChangeEmailRequest */
        ChangeEmailRequest: {
            /** Password */
            password: string;
            /** New Email */
            new_email: string;
        };
        /** ChangePasswordRequest */
        ChangePasswordRequest: {
            /** Current Password */
            current_password: string;
            /** New Password */
            new_password: string;
        };
        /** CompletionItem */
        CompletionItem: {
            /** Key */
            key: string;
            /** Label */
            label: string;
            /** Hint */
            hint: string;
        };
        /**
         * ConnectionGoal
         * @enum {string}
         */
        ConnectionGoal: "meet_classmates" | "study_partners" | "project_teammates" | "advise_prospective" | "receive_mentorship" | "offer_mentorship" | "discover_communities";
        /** ConnectionOut */
        ConnectionOut: {
            /**
             * Id
             * Format: uuid
             */
            id: string;
            user: components["schemas"]["UserSummary"];
            /**
             * Created At
             * Format: date-time
             */
            created_at: string;
            /** Conversation Id */
            conversation_id?: string | null;
        };
        /**
         * ConnectionReason
         * @enum {string}
         */
        ConnectionReason: "ask_question" | "future_classmate" | "study_partner" | "project_teammate" | "mentorship" | "networking" | "other";
        /** ConnectionRequestCreate */
        ConnectionRequestCreate: {
            /**
             * Recipient Id
             * Format: uuid
             */
            recipient_id: string;
            reason: components["schemas"]["ConnectionReason"];
            /**
             * Message
             * @default
             */
            message: string;
            /** Question */
            question?: string | null;
            /** University Id */
            university_id?: string | null;
        };
        /**
         * ConnectionRequestOut
         * @description A request seen by one of its two members. ``user`` is the *other* member.
         */
        ConnectionRequestOut: {
            /**
             * Id
             * Format: uuid
             */
            id: string;
            direction: components["schemas"]["RequestDirection"];
            status: components["schemas"]["ConnectionRequestStatus"];
            reason: components["schemas"]["ConnectionReason"];
            /** Message */
            message: string;
            /** Question */
            question?: string | null;
            university?: components["schemas"]["UniversityRef"] | null;
            user: components["schemas"]["UserSummary"];
            /**
             * Created At
             * Format: date-time
             */
            created_at: string;
            /** Responded At */
            responded_at?: string | null;
            /** Connection Id */
            connection_id?: string | null;
        };
        /**
         * ConnectionRequestStatus
         * @description pending -> accepted | declined (recipient) | canceled (sender);
         *     accepted -> removed (either member removed the connection later).
         * @enum {string}
         */
        ConnectionRequestStatus: "pending" | "accepted" | "declined" | "canceled" | "removed";
        /** ConnectionRequestUpdate */
        ConnectionRequestUpdate: {
            action: components["schemas"]["RequestAction"];
        };
        /**
         * ConnectionState
         * @description Where you stand with another member. Members you can't see read as ``none`` /
         *     ``unavailable`` (the response never reveals blocks, hidden profiles or missing accounts).
         */
        ConnectionState: {
            /**
             * User Id
             * Format: uuid
             */
            user_id: string;
            /** @default none */
            connection_status: components["schemas"]["ConnectionStatus"];
            /** Connection Id */
            connection_id?: string | null;
            /** Pending Request Id */
            pending_request_id?: string | null;
            request_direction?: components["schemas"]["RequestDirection"] | null;
            /**
             * Can Request
             * @default false
             */
            can_request: boolean;
            cannot_request_reason?: components["schemas"]["CannotRequestReason"] | null;
            /**
             * Can Ask Question
             * @default false
             */
            can_ask_question: boolean;
        };
        /**
         * ConnectionStatus
         * @enum {string}
         */
        ConnectionStatus: "none" | "pending_outgoing" | "pending_incoming" | "connected";
        /**
         * ContentStatus
         * @enum {string}
         */
        ContentStatus: "visible" | "hidden" | "removed";
        /**
         * Contributions
         * @description A member's public Q&A activity, as you may see it (blocked or hidden content excluded).
         */
        Contributions: {
            /**
             * Questions
             * @default 0
             */
            questions: number;
            /**
             * Answers
             * @default 0
             */
            answers: number;
            /**
             * Accepted Answers
             * @default 0
             */
            accepted_answers: number;
            /**
             * Helpful Votes
             * @default 0
             */
            helpful_votes: number;
            /** Recent Questions */
            recent_questions?: components["schemas"]["QuestionCard"][];
            /** Recent Answers */
            recent_answers?: components["schemas"]["AnswerSnippet"][];
        };
        /**
         * ConversationContext
         * @description The accepted request behind the current connection, pinned at the top of the thread.
         */
        ConversationContext: {
            reason: components["schemas"]["ConnectionReason"];
            /** Message */
            message: string;
            /** Question */
            question?: string | null;
            /** Sent By Me */
            sent_by_me: boolean;
            /**
             * Created At
             * Format: date-time
             */
            created_at: string;
        };
        /** ConversationDetail */
        ConversationDetail: {
            /**
             * Id
             * Format: uuid
             */
            id: string;
            other_user: components["schemas"]["UserSummary"];
            last_message?: components["schemas"]["LastMessage"] | null;
            /**
             * Last Message At
             * Format: date-time
             */
            last_message_at: string;
            /**
             * Unread Count
             * @default 0
             */
            unread_count: number;
            /**
             * Can Send
             * @default false
             */
            can_send: boolean;
            cannot_send_reason?: components["schemas"]["CannotSendReason"] | null;
            /**
             * Last Message Seq
             * @default 0
             */
            last_message_seq: number;
            /**
             * Last Read Seq
             * @default 0
             */
            last_read_seq: number;
            context?: components["schemas"]["ConversationContext"] | null;
            /**
             * Created At
             * Format: date-time
             */
            created_at: string;
        };
        /**
         * ConversationOpen
         * @description Open (or find) the direct conversation with a connected member.
         */
        ConversationOpen: {
            /**
             * User Id
             * Format: uuid
             */
            user_id: string;
        };
        /**
         * ConversationSummary
         * @description An inbox row. ``other_user`` is masked when that member is unavailable to you.
         */
        ConversationSummary: {
            /**
             * Id
             * Format: uuid
             */
            id: string;
            other_user: components["schemas"]["UserSummary"];
            last_message?: components["schemas"]["LastMessage"] | null;
            /**
             * Last Message At
             * Format: date-time
             */
            last_message_at: string;
            /**
             * Unread Count
             * @default 0
             */
            unread_count: number;
            /**
             * Can Send
             * @default false
             */
            can_send: boolean;
            cannot_send_reason?: components["schemas"]["CannotSendReason"] | null;
        };
        /** CourseCard */
        CourseCard: {
            course: components["schemas"]["CourseOut"];
            /** Question Count */
            question_count: number;
            /** Student Count */
            student_count?: number | null;
        };
        /**
         * CourseCreate
         * @description Submit a missing course. ``subject`` is upper-cased; both codes are trimmed.
         */
        CourseCreate: {
            /**
             * University Id
             * Format: uuid
             */
            university_id: string;
            /** Subject */
            subject: string;
            /** Number */
            number: string;
            /** Title */
            title: string;
        };
        /** CourseDetail */
        CourseDetail: {
            course: components["schemas"]["CourseOut"];
            university: components["schemas"]["UniversityRef"];
            /** Question Count */
            question_count: number;
            /** Student Count */
            student_count?: number | null;
        };
        /**
         * CourseOut
         * @description A course as returned by catalog endpoints.
         *
         *     ``pending_review`` is true for a user-submitted course that a moderator hasn't approved yet;
         *     only its submitter sees it in lists until then.
         */
        CourseOut: {
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /**
             * University Id
             * Format: uuid
             */
            university_id: string;
            /** Subject */
            subject: string;
            /** Number */
            number: string;
            /** Title */
            title: string;
            /** Code */
            code: string;
            data_source: components["schemas"]["DataSource"];
            /**
             * Pending Review
             * @default false
             */
            pending_review: boolean;
        };
        /** CourseRef */
        CourseRef: {
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /**
             * University Id
             * Format: uuid
             */
            university_id: string;
            /** Subject */
            subject: string;
            /** Number */
            number: string;
            /** Title */
            title: string;
            /** Code */
            code: string;
            data_source: components["schemas"]["DataSource"];
        };
        /** CourseSelection */
        CourseSelection: {
            /** Courses */
            courses: components["schemas"]["CourseSelectionItem"][];
        };
        /** CourseSelectionItem */
        CourseSelectionItem: {
            /**
             * Course Id
             * Format: uuid
             */
            course_id: string;
            status: components["schemas"]["CourseStatus"];
            /** Term */
            term?: string | null;
        };
        /**
         * CourseStatus
         * @enum {string}
         */
        CourseStatus: "completed" | "current" | "planned";
        /** CursorPage[ConversationSummary] */
        CursorPage_ConversationSummary_: {
            /** Items */
            items: components["schemas"]["ConversationSummary"][];
            /** Next Cursor */
            next_cursor?: string | null;
            /**
             * Has More
             * @default false
             */
            has_more: boolean;
        };
        /** CursorPage[MessageOut] */
        CursorPage_MessageOut_: {
            /** Items */
            items: components["schemas"]["MessageOut"][];
            /** Next Cursor */
            next_cursor?: string | null;
            /**
             * Has More
             * @default false
             */
            has_more: boolean;
        };
        /** CursorPage[NotificationOut] */
        CursorPage_NotificationOut_: {
            /** Items */
            items: components["schemas"]["NotificationOut"][];
            /** Next Cursor */
            next_cursor?: string | null;
            /**
             * Has More
             * @default false
             */
            has_more: boolean;
        };
        /**
         * DataSource
         * @enum {string}
         */
        DataSource: "demo_seed" | "official" | "admin" | "user_submitted";
        /** DeleteAccountRequest */
        DeleteAccountRequest: {
            /** Password */
            password: string;
            /**
             * Delete Content
             * @default false
             */
            delete_content: boolean;
        };
        /**
         * DomainReviewReceived
         * @description The same answer whatever the domain's review state (D4c-4).
         */
        DomainReviewReceived: {
            /**
             * Status
             * @default received
             * @constant
             */
            status: "received";
        };
        /**
         * DomainReviewRequest
         * @description D4c-1: "please review my school's email domain". The **domain only**: clients extract it
         *     from an address before sending, and the server refuses anything that still looks like one.
         */
        DomainReviewRequest: {
            /**
             * University Id
             * Format: uuid
             */
            university_id: string;
            /** Domain */
            domain: string;
        };
        /**
         * EmailDomainCheck
         * @description Registration hint: ``institutional`` addresses may be lost after graduation, so the UI
         *     suggests a personal address for the account (institutional ones verify affiliations).
         */
        EmailDomainCheck: {
            /** Institutional */
            institutional: boolean;
            university?: components["schemas"]["UniversityRef"] | null;
        };
        /** ErrorDetail */
        ErrorDetail: {
            /** Code */
            code: string;
            /** Message */
            message: string;
            /** Details */
            details?: unknown;
            /** Request Id */
            request_id?: string | null;
        };
        /** ErrorResponse */
        ErrorResponse: {
            error: components["schemas"]["ErrorDetail"];
        };
        /** ForgotPasswordRequest */
        ForgotPasswordRequest: {
            /** Email */
            email: string;
        };
        /** HealthOut */
        HealthOut: {
            /** Status */
            status: string;
            /** Database */
            database?: string | null;
        };
        /**
         * InstitutionControl
         * @enum {string}
         */
        InstitutionControl: "public" | "private_nonprofit" | "private_for_profit";
        /**
         * InstitutionGroupKind
         * @description A multi-institution or multi-campus organization: never listed as an institution.
         *
         *     ``organization`` is what IPEDS says (``F1SYSTYP``/``F1SYSCOD``) without saying which kind;
         *     ``system`` and ``district`` are set by staff (D3-2: never assumed).
         * @enum {string}
         */
        InstitutionGroupKind: "organization" | "system" | "district";
        /**
         * InstitutionGroupRef
         * @description The multi-institution system or organization an institution reports with (IPEDS). The
         *     group is not the institution: its name says nothing about this campus.
         */
        InstitutionGroupRef: {
            /** Name */
            name: string;
            kind: components["schemas"]["InstitutionGroupKind"];
        };
        /**
         * InstitutionLevel
         * @enum {string}
         */
        InstitutionLevel: "four_year" | "two_year" | "less_than_two_year";
        /**
         * InstitutionSource
         * @description Where an official record comes from, and when a person last checked it against an
         *     independent official source (College Navigator).
         */
        InstitutionSource: {
            /** Provider */
            provider: string;
            /** Release */
            release?: string | null;
            /** Unitid */
            unitid: number;
            /** Imported At */
            imported_at?: string | null;
            /** Validated At */
            validated_at?: string | null;
            /** Profile Url */
            profile_url: string;
        };
        /** IntendedMajorSelection */
        IntendedMajorSelection: {
            /** Major Ids */
            major_ids: string[];
        };
        /** InterestGroup */
        InterestGroup: {
            /** Category */
            category: string;
            /** Interests */
            interests: components["schemas"]["InterestRef"][];
        };
        /** InterestRef */
        InterestRef: {
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /** Slug */
            slug: string;
            /** Name */
            name: string;
            /** Category */
            category: string;
        };
        /** InterestSelection */
        InterestSelection: {
            /** Interest Ids */
            interest_ids: string[];
        };
        /** LastMessage */
        LastMessage: {
            /** Seq */
            seq: number;
            /** Preview */
            preview: string;
            /** Is Mine */
            is_mine: boolean;
            /**
             * Created At
             * Format: date-time
             */
            created_at: string;
        };
        /** LoginRequest */
        LoginRequest: {
            /** Email */
            email: string;
            /** Password */
            password: string;
        };
        /** MajorRef */
        MajorRef: {
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /** Slug */
            slug: string;
            /** Name */
            name: string;
            /** Field */
            field?: string | null;
        };
        /** MatchReason */
        MatchReason: {
            type: components["schemas"]["MatchReasonType"];
            /** Label */
            label: string;
        };
        /**
         * MatchReasonType
         * @enum {string}
         */
        MatchReasonType: "same_major" | "shared_courses" | "shared_interests" | "same_academic_year" | "transfer_experience" | "transferred_from_your_university" | "mentorship";
        /**
         * Me
         * @description The signed-in user's own account view.
         */
        Me: {
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /** Email */
            email: string;
            role: components["schemas"]["UserRole"];
            status: components["schemas"]["UserStatus"];
            /** Email Verified */
            email_verified: boolean;
            /** Onboarding Completed */
            onboarding_completed: boolean;
            /** Display Name */
            display_name: string;
            /** Is Demo */
            is_demo: boolean;
            /**
             * Created At
             * Format: date-time
             */
            created_at: string;
            /** Active Membership Id */
            active_membership_id?: string | null;
            /**
             * Memberships
             * @default []
             */
            memberships: components["schemas"]["MembershipOut"][];
        };
        /**
         * MembershipCreate
         * @description Add a relationship with a university.
         *
         *     The first membership becomes primary automatically. ``is_public`` defaults to true only for
         *     an enrolled or alumni primary membership (pre-enrollment interest stays private).
         */
        MembershipCreate: {
            /**
             * University Id
             * Format: uuid
             */
            university_id: string;
            relationship: components["schemas"]["MembershipRelationship"];
            /** Major Id */
            major_id?: string | null;
            /** Minor Id */
            minor_id?: string | null;
            /** Start Year */
            start_year?: number | null;
            /** Graduation Year */
            graduation_year?: number | null;
            /**
             * Is Transfer
             * @default false
             */
            is_transfer: boolean;
            /** Transferred From University Id */
            transferred_from_university_id?: string | null;
            /** Is Public */
            is_public?: boolean | null;
            /** Is Primary */
            is_primary?: boolean | null;
        };
        /**
         * MembershipOut
         * @description The owner's full view of one of their memberships.
         */
        MembershipOut: {
            /**
             * Id
             * Format: uuid
             */
            id: string;
            university: components["schemas"]["UniversityRef"];
            relationship: components["schemas"]["MembershipRelationship"];
            /** Is Primary */
            is_primary: boolean;
            major?: components["schemas"]["MajorRef"] | null;
            minor?: components["schemas"]["MajorRef"] | null;
            /** Start Year */
            start_year?: number | null;
            /** Graduation Year */
            graduation_year?: number | null;
            /**
             * Is Transfer
             * @default false
             */
            is_transfer: boolean;
            transferred_from?: components["schemas"]["UniversityRef"] | null;
            /**
             * Is Public
             * @default true
             */
            is_public: boolean;
            verification_status: components["schemas"]["VerificationStatus"];
            /** Verified At */
            verified_at?: string | null;
            /** Verified Domain */
            verified_domain?: string | null;
            /** Verification Expires At */
            verification_expires_at?: string | null;
            /** @default unverified */
            verification_detail: components["schemas"]["VerificationDetail"];
            verification_detail_reason?: components["schemas"]["VerificationStateReason"] | null;
            /** Verification Scope */
            verification_scope?: ("institution" | "shared") | null;
            /** Shared Group Name */
            shared_group_name?: string | null;
            /** Verification Extended Until */
            verification_extended_until?: string | null;
            /**
             * Created At
             * Format: date-time
             */
            created_at: string;
            /**
             * Updated At
             * Format: date-time
             */
            updated_at: string;
        };
        /**
         * MembershipRelationship
         * @enum {string}
         */
        MembershipRelationship: "prospective" | "applied" | "admitted" | "enrolled" | "alumni";
        /**
         * MembershipUpdate
         * @description Partial update. Omitted fields are unchanged; ``null`` clears an optional field.
         *
         *     ``university_id`` is immutable (verification evidence is tied to it), so it is rejected.
         *     Changing the relationship keeps verification evidence.
         */
        MembershipUpdate: {
            relationship?: components["schemas"]["MembershipRelationship"] | null;
            /** Major Id */
            major_id?: string | null;
            /** Minor Id */
            minor_id?: string | null;
            /** Start Year */
            start_year?: number | null;
            /** Graduation Year */
            graduation_year?: number | null;
            /** Is Transfer */
            is_transfer?: boolean | null;
            /** Transferred From University Id */
            transferred_from_university_id?: string | null;
            /** Is Public */
            is_public?: boolean | null;
            /** Is Primary */
            is_primary?: boolean | null;
        };
        /**
         * MentorshipPreference
         * @enum {string}
         */
        MentorshipPreference: "none" | "seeking" | "offering" | "both";
        /** MessageCreate */
        MessageCreate: {
            /** Body */
            body: string;
            /**
             * Client Message Id
             * Format: uuid
             */
            client_message_id: string;
        };
        /** MessageOut */
        MessageOut: {
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /**
             * Conversation Id
             * Format: uuid
             */
            conversation_id: string;
            /** Seq */
            seq: number;
            /** Sender Id */
            sender_id?: string | null;
            /** Is Mine */
            is_mine: boolean;
            /** Body */
            body: string;
            /**
             * Created At
             * Format: date-time
             */
            created_at: string;
            /** Client Message Id */
            client_message_id?: string | null;
        };
        /** MyCourse */
        MyCourse: {
            course: components["schemas"]["CourseRef"];
            status: components["schemas"]["CourseStatus"];
            /** Term */
            term?: string | null;
            /** Peer Count */
            peer_count?: number | null;
        };
        /**
         * NotificationOut
         * @description One in-app notification. ``title``, ``body`` and ``link`` are rendered at read time from
         *     current data, so renamed or deleted records never leave stale text behind.
         */
        NotificationOut: {
            /**
             * Id
             * Format: uuid
             */
            id: string;
            type: components["schemas"]["NotificationType"];
            actor?: components["schemas"]["UserSummary"] | null;
            /** Entity Type */
            entity_type?: string | null;
            /** Entity Id */
            entity_id?: string | null;
            /** Data */
            data: {
                [key: string]: unknown;
            };
            /** Title */
            title: string;
            /** Body */
            body?: string | null;
            /** Link */
            link?: string | null;
            /** Read At */
            read_at?: string | null;
            /**
             * Created At
             * Format: date-time
             */
            created_at: string;
        };
        /**
         * NotificationType
         * @enum {string}
         */
        NotificationType: "connection_request_received" | "connection_request_accepted" | "new_message" | "question_answered" | "answer_marked_helpful" | "verification_completed" | "security_alert" | "moderation_notice" | "report_received" | "domain_request_decided" | "verification_suspended" | "verification_restored" | "verification_cleared" | "verification_expired";
        /**
         * OnboardingComplete
         * @description Lists left out (null) keep their current values; ``[]`` clears them.
         */
        OnboardingComplete: {
            /** Goals */
            goals?: components["schemas"]["OnboardingGoal"][];
            /** Memberships */
            memberships?: components["schemas"]["OnboardingMembership"][];
            /** Intended Major Ids */
            intended_major_ids?: string[] | null;
            academic_year?: components["schemas"]["AcademicYear"] | null;
            /** Courses */
            courses?: components["schemas"]["OnboardingCourse"][] | null;
            /** New Courses */
            new_courses?: components["schemas"]["OnboardingNewCourse"][];
            /** Interest Ids */
            interest_ids?: string[] | null;
            /** Skills */
            skills?: string[] | null;
            /** Connection Goals */
            connection_goals?: components["schemas"]["ConnectionGoal"][] | null;
            mentorship?: components["schemas"]["MentorshipPreference"] | null;
            /** Available To Help */
            available_to_help?: boolean | null;
            preferences?: components["schemas"]["OnboardingPreferences"];
        };
        /** OnboardingCourse */
        OnboardingCourse: {
            /**
             * Course Id
             * Format: uuid
             */
            course_id: string;
            status: components["schemas"]["CourseStatus"];
            /** Term */
            term?: string | null;
        };
        /**
         * OnboardingGoal
         * @enum {string}
         */
        OnboardingGoal: "exploring" | "preparing_to_enroll" | "attending" | "alumni_mentoring";
        /** OnboardingMembership */
        OnboardingMembership: {
            /**
             * University Id
             * Format: uuid
             */
            university_id: string;
            relationship: components["schemas"]["MembershipRelationship"];
            /** Major Id */
            major_id?: string | null;
            /** Graduation Year */
            graduation_year?: number | null;
            /** Start Year */
            start_year?: number | null;
            /**
             * Is Transfer
             * @default false
             */
            is_transfer: boolean;
            /** Transferred From University Id */
            transferred_from_university_id?: string | null;
            /** Is Public */
            is_public?: boolean | null;
            /**
             * Is Primary
             * @default false
             */
            is_primary: boolean;
        };
        /**
         * OnboardingNewCourse
         * @description A course missing from the catalog (created hidden until a moderator approves it).
         *     Only for universities you attend or attended; it's added to your courses.
         */
        OnboardingNewCourse: {
            /**
             * University Id
             * Format: uuid
             */
            university_id: string;
            /** Subject */
            subject: string;
            /** Number */
            number: string;
            /** Title */
            title: string;
            /** @default completed */
            status: components["schemas"]["CourseStatus"];
            /** Term */
            term?: string | null;
        };
        /** OnboardingPreferences */
        OnboardingPreferences: {
            /** Discoverable */
            discoverable?: boolean | null;
            profile_visibility?: components["schemas"]["ProfileVisibility"] | null;
            course_visibility?: components["schemas"]["ProfileVisibility"] | null;
            /** Accepts Connection Requests */
            accepts_connection_requests?: boolean | null;
            /** Accepts Prospective Questions */
            accepts_prospective_questions?: boolean | null;
            /** Show Academic Context */
            show_academic_context?: boolean | null;
            /** Email Connection Requests */
            email_connection_requests?: boolean | null;
            /** Email Connection Accepted */
            email_connection_accepted?: boolean | null;
            /** Email Messages */
            email_messages?: boolean | null;
            /** Email Answers */
            email_answers?: boolean | null;
        };
        /**
         * OperatingStatus
         * @enum {string}
         */
        OperatingStatus: "open" | "closed" | "merged";
        /**
         * OwnProfile
         * @description The owner's full view of their profile (``GET /profiles/me``).
         */
        OwnProfile: {
            /**
             * User Id
             * Format: uuid
             */
            user_id: string;
            /** Display Name */
            display_name: string;
            /** Headline */
            headline?: string | null;
            /** Bio */
            bio?: string | null;
            /** Pronouns */
            pronouns?: string | null;
            academic_year?: components["schemas"]["AcademicYear"] | null;
            /** Is International */
            is_international?: boolean | null;
            mentorship: components["schemas"]["MentorshipPreference"];
            /** Available To Help */
            available_to_help: boolean;
            /** Availability Note */
            availability_note?: string | null;
            /** Connection Goals */
            connection_goals: components["schemas"]["ConnectionGoal"][];
            /** Clubs */
            clubs: string[];
            /** Career Goals */
            career_goals?: string | null;
            /** Projects */
            projects: components["schemas"]["ProjectOut"][];
            status: components["schemas"]["ContentStatus"];
            /** Interests */
            interests: components["schemas"]["InterestRef"][];
            /** Skills */
            skills: components["schemas"]["SkillRef"][];
            /** Courses */
            courses: components["schemas"]["UserCourseRef"][];
            /** Intended Majors */
            intended_majors: components["schemas"]["MajorRef"][];
            /** Memberships */
            memberships: components["schemas"]["MembershipOut"][];
            preferences: components["schemas"]["PreferencesOut"];
            /** Onboarding Completed */
            onboarding_completed: boolean;
            /** Onboarding Goals */
            onboarding_goals: components["schemas"]["OnboardingGoal"][];
            completion: components["schemas"]["ProfileCompletion"];
            /**
             * Updated At
             * Format: date-time
             */
            updated_at: string;
        };
        /** Page[AnswerOut] */
        Page_AnswerOut_: {
            /** Items */
            items: components["schemas"]["AnswerOut"][];
            /** Total */
            total: number;
            /** Limit */
            limit: number;
            /** Offset */
            offset: number;
        };
        /** Page[BlockOut] */
        Page_BlockOut_: {
            /** Items */
            items: components["schemas"]["BlockOut"][];
            /** Total */
            total: number;
            /** Limit */
            limit: number;
            /** Offset */
            offset: number;
        };
        /** Page[ConnectionOut] */
        Page_ConnectionOut_: {
            /** Items */
            items: components["schemas"]["ConnectionOut"][];
            /** Total */
            total: number;
            /** Limit */
            limit: number;
            /** Offset */
            offset: number;
        };
        /** Page[ConnectionRequestOut] */
        Page_ConnectionRequestOut_: {
            /** Items */
            items: components["schemas"]["ConnectionRequestOut"][];
            /** Total */
            total: number;
            /** Limit */
            limit: number;
            /** Offset */
            offset: number;
        };
        /** Page[CourseCard] */
        Page_CourseCard_: {
            /** Items */
            items: components["schemas"]["CourseCard"][];
            /** Total */
            total: number;
            /** Limit */
            limit: number;
            /** Offset */
            offset: number;
        };
        /** Page[CourseOut] */
        Page_CourseOut_: {
            /** Items */
            items: components["schemas"]["CourseOut"][];
            /** Total */
            total: number;
            /** Limit */
            limit: number;
            /** Offset */
            offset: number;
        };
        /** Page[MajorRef] */
        Page_MajorRef_: {
            /** Items */
            items: components["schemas"]["MajorRef"][];
            /** Total */
            total: number;
            /** Limit */
            limit: number;
            /** Offset */
            offset: number;
        };
        /** Page[QuestionCard] */
        Page_QuestionCard_: {
            /** Items */
            items: components["schemas"]["QuestionCard"][];
            /** Total */
            total: number;
            /** Limit */
            limit: number;
            /** Offset */
            offset: number;
        };
        /** Page[SkillRef] */
        Page_SkillRef_: {
            /** Items */
            items: components["schemas"]["SkillRef"][];
            /** Total */
            total: number;
            /** Limit */
            limit: number;
            /** Offset */
            offset: number;
        };
        /** Page[StudentCard] */
        Page_StudentCard_: {
            /** Items */
            items: components["schemas"]["StudentCard"][];
            /** Total */
            total: number;
            /** Limit */
            limit: number;
            /** Offset */
            offset: number;
        };
        /** Page[UniversityCard] */
        Page_UniversityCard_: {
            /** Items */
            items: components["schemas"]["UniversityCard"][];
            /** Total */
            total: number;
            /** Limit */
            limit: number;
            /** Offset */
            offset: number;
        };
        /** Page[UserSummary] */
        Page_UserSummary_: {
            /** Items */
            items: components["schemas"]["UserSummary"][];
            /** Total */
            total: number;
            /** Limit */
            limit: number;
            /** Offset */
            offset: number;
        };
        /** PasswordConfirmation */
        PasswordConfirmation: {
            /** Password */
            password: string;
        };
        /** PreferencesOut */
        PreferencesOut: {
            /** Discoverable */
            discoverable: boolean;
            profile_visibility: components["schemas"]["ProfileVisibility"];
            course_visibility: components["schemas"]["ProfileVisibility"];
            /** Accepts Connection Requests */
            accepts_connection_requests: boolean;
            /** Accepts Prospective Questions */
            accepts_prospective_questions: boolean;
            /** Show Academic Context */
            show_academic_context: boolean;
            /** Email Connection Requests */
            email_connection_requests: boolean;
            /** Email Connection Accepted */
            email_connection_accepted: boolean;
            /** Email Messages */
            email_messages: boolean;
            /** Email Answers */
            email_answers: boolean;
            /** Active Membership Id */
            active_membership_id?: string | null;
        };
        /**
         * PreferencesUpdate
         * @description PATCH semantics. ``active_membership_id`` must be one of your memberships (or null).
         */
        PreferencesUpdate: {
            /** Discoverable */
            discoverable?: boolean | null;
            profile_visibility?: components["schemas"]["ProfileVisibility"] | null;
            course_visibility?: components["schemas"]["ProfileVisibility"] | null;
            /** Accepts Connection Requests */
            accepts_connection_requests?: boolean | null;
            /** Accepts Prospective Questions */
            accepts_prospective_questions?: boolean | null;
            /** Show Academic Context */
            show_academic_context?: boolean | null;
            /** Email Connection Requests */
            email_connection_requests?: boolean | null;
            /** Email Connection Accepted */
            email_connection_accepted?: boolean | null;
            /** Email Messages */
            email_messages?: boolean | null;
            /** Email Answers */
            email_answers?: boolean | null;
            /** Active Membership Id */
            active_membership_id?: string | null;
        };
        /** ProfileCompletion */
        ProfileCompletion: {
            /** Percent */
            percent: number;
            /** Missing */
            missing: components["schemas"]["CompletionItem"][];
        };
        /**
         * ProfileUpdate
         * @description PATCH semantics: omitted fields are unchanged; ``null`` (or "") clears optional text.
         */
        ProfileUpdate: {
            /** Display Name */
            display_name?: string | null;
            /** Headline */
            headline?: string | null;
            /** Bio */
            bio?: string | null;
            /** Pronouns */
            pronouns?: string | null;
            academic_year?: components["schemas"]["AcademicYear"] | null;
            /** Is International */
            is_international?: boolean | null;
            mentorship?: components["schemas"]["MentorshipPreference"] | null;
            /** Available To Help */
            available_to_help?: boolean | null;
            /** Availability Note */
            availability_note?: string | null;
            /** Connection Goals */
            connection_goals?: components["schemas"]["ConnectionGoal"][] | null;
            /** Clubs */
            clubs?: string[] | null;
            /** Career Goals */
            career_goals?: string | null;
            /** Projects */
            projects?: components["schemas"]["ProjectIn"][] | null;
        };
        /**
         * ProfileVisibility
         * @enum {string}
         */
        ProfileVisibility: "members" | "university" | "connections";
        /**
         * ProgramOut
         * @description One program the institution reported to IPEDS Completions for the award year.
         */
        ProgramOut: {
            /** Cip Code */
            cip_code: string;
            /** Title */
            title: string;
            /** Award Level */
            award_level: number;
            /** Award */
            award: string;
            /** Undergraduate */
            undergraduate: boolean;
            /** Completions */
            completions: number;
        };
        /** ProjectIn */
        ProjectIn: {
            /** Name */
            name: string;
            /** Description */
            description?: string | null;
            /** Url */
            url?: string | null;
        };
        /** ProjectOut */
        ProjectOut: {
            /** Name */
            name: string;
            /** Description */
            description?: string | null;
            /** Url */
            url?: string | null;
        };
        /**
         * PublicAuthor
         * @description Author of public Q&A content. ``id`` is present only when the viewer may open the
         *     profile (never for anonymous viewers). ``academic_context`` only with per-post consent.
         */
        PublicAuthor: {
            /** Id */
            id?: string | null;
            /** Display Name */
            display_name: string;
            /** Headline */
            headline?: string | null;
            /**
             * Is Demo
             * @default false
             */
            is_demo: boolean;
            /**
             * Masked
             * @default false
             */
            masked: boolean;
            /**
             * Profile Visible
             * @default false
             */
            profile_visible: boolean;
            academic_context?: components["schemas"]["AffiliationBadge"] | null;
        };
        /**
         * PublicCourse
         * @description A course on another member's profile. The term is never included.
         */
        PublicCourse: {
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /**
             * University Id
             * Format: uuid
             */
            university_id: string;
            /** Code */
            code: string;
            /** Title */
            title: string;
            status: components["schemas"]["CourseStatus"];
        };
        /**
         * PublicProfile
         * @description Field allow-list for viewing a member. Only public affiliations; ``is_international``
         *     only when true; ``courses`` is null when the owner's course visibility excludes you.
         */
        PublicProfile: {
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /** Display Name */
            display_name: string;
            /** Headline */
            headline?: string | null;
            /** Bio */
            bio?: string | null;
            /** Pronouns */
            pronouns?: string | null;
            academic_year?: components["schemas"]["AcademicYear"] | null;
            /** Is International */
            is_international?: true | null;
            mentorship: components["schemas"]["MentorshipPreference"];
            /** Available To Help */
            available_to_help: boolean;
            /** Availability Note */
            availability_note?: string | null;
            /** Connection Goals */
            connection_goals: components["schemas"]["ConnectionGoal"][];
            /** Clubs */
            clubs: string[];
            /** Career Goals */
            career_goals?: string | null;
            /** Projects */
            projects: components["schemas"]["ProjectOut"][];
            /** Interests */
            interests: components["schemas"]["InterestRef"][];
            /** Skills */
            skills: components["schemas"]["SkillRef"][];
            /** Affiliations */
            affiliations: components["schemas"]["AffiliationBadge"][];
            /** Courses */
            courses?: components["schemas"]["PublicCourse"][] | null;
            /**
             * Is Demo
             * @default false
             */
            is_demo: boolean;
            viewer_context: components["schemas"]["ViewerContext"];
        };
        /**
         * QuestionCard
         * @description A question in a list. ``author`` is null once the author deleted their account;
         *     ``author.masked`` when the author is unavailable to you.
         */
        QuestionCard: {
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /** Title */
            title: string;
            /** Excerpt */
            excerpt: string;
            category: components["schemas"]["QuestionCategory"];
            university?: components["schemas"]["UniversityRef"] | null;
            author?: components["schemas"]["PublicAuthor"] | null;
            /**
             * Answer Count
             * @default 0
             */
            answer_count: number;
            /**
             * Helpful Count
             * @default 0
             */
            helpful_count: number;
            /**
             * Has Accepted Answer
             * @default false
             */
            has_accepted_answer: boolean;
            /**
             * Created At
             * Format: date-time
             */
            created_at: string;
            /** Edited At */
            edited_at?: string | null;
            /**
             * Last Activity At
             * Format: date-time
             */
            last_activity_at: string;
            /**
             * Is Saved
             * @default false
             */
            is_saved: boolean;
            /** @default visible */
            status: components["schemas"]["ContentStatus"];
        };
        /**
         * QuestionCategory
         * @enum {string}
         */
        QuestionCategory: "admissions" | "academics" | "transfer" | "courses" | "professors" | "curriculum" | "internships" | "research" | "housing" | "campus_life" | "financial_aid" | "clubs" | "careers" | "international" | "general";
        /** QuestionCreate */
        QuestionCreate: {
            /**
             * University Id
             * Format: uuid
             */
            university_id: string;
            category: components["schemas"]["QuestionCategory"];
            /** Title */
            title: string;
            /** Body */
            body: string;
            /** Major Id */
            major_id?: string | null;
            /** Course Id */
            course_id?: string | null;
            /** Share Academic Context */
            share_academic_context?: boolean | null;
        };
        /** QuestionDetail */
        QuestionDetail: {
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /** Title */
            title: string;
            /** Body */
            body: string;
            category: components["schemas"]["QuestionCategory"];
            university?: components["schemas"]["UniversityRef"] | null;
            major?: components["schemas"]["MajorRef"] | null;
            course?: components["schemas"]["CourseRef"] | null;
            author?: components["schemas"]["PublicAuthor"] | null;
            /**
             * Share Academic Context
             * @default false
             */
            share_academic_context: boolean;
            /** @default visible */
            status: components["schemas"]["ContentStatus"];
            /**
             * Created At
             * Format: date-time
             */
            created_at: string;
            /** Edited At */
            edited_at?: string | null;
            /**
             * Answer Count
             * @default 0
             */
            answer_count: number;
            /** Accepted Answer Id */
            accepted_answer_id?: string | null;
            /** Answers */
            answers?: components["schemas"]["AnswerOut"][];
            /**
             * Answers Has More
             * @default false
             */
            answers_has_more: boolean;
            viewer?: components["schemas"]["QuestionViewer"];
        };
        /**
         * QuestionSort
         * @enum {string}
         */
        QuestionSort: "newest" | "activity" | "helpful" | "answers" | "relevant";
        /**
         * QuestionUpdate
         * @description Only the fields you send change. The university can't change (answers refer to it).
         */
        QuestionUpdate: {
            /** Title */
            title?: string | null;
            /** Body */
            body?: string | null;
            category?: components["schemas"]["QuestionCategory"] | null;
            /** Share Academic Context */
            share_academic_context?: boolean | null;
        };
        /** QuestionViewer */
        QuestionViewer: {
            /**
             * Is Author
             * @default false
             */
            is_author: boolean;
            /**
             * Is Saved
             * @default false
             */
            is_saved: boolean;
            /**
             * Can Answer
             * @default false
             */
            can_answer: boolean;
            /**
             * Can Edit
             * @default false
             */
            can_edit: boolean;
        };
        /** ReadRequest */
        ReadRequest: {
            /** Up To Seq */
            up_to_seq: number;
        };
        /** ReadState */
        ReadState: {
            /** Last Read Seq */
            last_read_seq: number;
            /** Unread Count */
            unread_count: number;
        };
        /**
         * RecommendationScope
         * @enum {string}
         */
        RecommendationScope: "active" | "considered";
        /** Recommendations */
        Recommendations: {
            /** Items */
            items: components["schemas"]["StudentCard"][];
            scope?: components["schemas"]["RecommendationScope"] | null;
            /**
             * Universities
             * @description Universities used as context (empty = overall)
             */
            universities?: components["schemas"]["UniversityRef"][];
        };
        /** RegisterRequest */
        RegisterRequest: {
            /** Email */
            email: string;
            /** Password */
            password: string;
            /** Display Name */
            display_name: string;
            /**
             * Age Confirmed
             * @constant
             */
            age_confirmed: true;
            /**
             * Terms Accepted
             * @constant
             */
            terms_accepted: true;
        };
        /**
         * ReportCreate
         * @description ``user``: an account (its profile is snapshotted). ``conversation``: messages in one of
         *     your conversations; ``target_id`` is the conversation, ``message_ids`` the 1-20 messages
         *     the other member sent that you choose to share, and ``share_messages`` must be true (your
         *     explicit consent to show them to moderators). ``question`` / ``answer``: a public post
         *     (``target_id`` is its id).
         */
        ReportCreate: {
            target_type: components["schemas"]["ReportTargetType"];
            /**
             * Target Id
             * Format: uuid
             */
            target_id: string;
            reason: components["schemas"]["ReportReason"];
            /** Details */
            details?: string | null;
            /** Message Ids */
            message_ids?: string[] | null;
            /** Share Messages */
            share_messages?: boolean | null;
        };
        /**
         * ReportReason
         * @enum {string}
         */
        ReportReason: "spam" | "harassment" | "hate" | "inappropriate" | "impersonation" | "misinformation" | "privacy_violation" | "safety_concern" | "other";
        /**
         * ReportReceipt
         * @description Neutral acknowledgement: no status, outcome or reviewer is ever shown to members.
         */
        ReportReceipt: {
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /**
             * Created At
             * Format: date-time
             */
            created_at: string;
        };
        /**
         * ReportTargetType
         * @enum {string}
         */
        ReportTargetType: "user" | "question" | "answer" | "conversation";
        /**
         * RequestAction
         * @enum {string}
         */
        RequestAction: "accept" | "decline" | "cancel";
        /**
         * RequestDirection
         * @enum {string}
         */
        RequestDirection: "incoming" | "outgoing";
        /** ResetPasswordRequest */
        ResetPasswordRequest: {
            /** Token */
            token: string;
            /** Password */
            password: string;
        };
        /**
         * SearchSort
         * @enum {string}
         */
        SearchSort: "relevance" | "recent";
        /** SessionOut */
        SessionOut: {
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /** User Agent */
            user_agent?: string | null;
            /**
             * Created At
             * Format: date-time
             */
            created_at: string;
            /**
             * Last Seen At
             * Format: date-time
             */
            last_seen_at: string;
            /**
             * Current
             * @default false
             */
            current: boolean;
        };
        /** SkillRef */
        SkillRef: {
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /** Slug */
            slug: string;
            /** Name */
            name: string;
        };
        /** SkillSelection */
        SkillSelection: {
            /** Skills */
            skills: string[];
        };
        /**
         * StudentCard
         * @description A discoverable member as a search/recommendation result.
         *
         *     ``affiliation`` is the public membership that matched the filters (or the best public one);
         *     shared items and reasons only use data the viewer is allowed to see.
         */
        StudentCard: {
            user: components["schemas"]["UserSummary"];
            academic_year?: components["schemas"]["AcademicYear"] | null;
            affiliation?: components["schemas"]["AffiliationBadge"] | null;
            /** Shared Interests */
            shared_interests?: components["schemas"]["InterestRef"][];
            /** Shared Courses */
            shared_courses?: components["schemas"]["CourseRef"][];
            /** Match Score */
            match_score: number;
            /** Match Reasons */
            match_reasons?: components["schemas"]["MatchReason"][];
            /** Match Explanation */
            match_explanation?: string | null;
            /** Can Request */
            can_request: boolean;
            cannot_request_reason?: components["schemas"]["CannotRequestReason"] | null;
            /** Can Ask Question */
            can_ask_question: boolean;
            /** @default none */
            connection_status: components["schemas"]["ConnectionStatus"];
            /** Pending Request Id */
            pending_request_id?: string | null;
            /** Connection Id */
            connection_id?: string | null;
        };
        /** TokenRequest */
        TokenRequest: {
            /** Token */
            token: string;
        };
        /**
         * UniversityCard
         * @description Directory entry. ``data_source = demo_seed`` marks demo data the UI must label.
         */
        UniversityCard: {
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /** Slug */
            slug: string;
            /** Name */
            name: string;
            /** Short Name */
            short_name?: string | null;
            /** City */
            city?: string | null;
            /** State */
            state?: string | null;
            /** Country */
            country: string;
            data_source: components["schemas"]["DataSource"];
            /**
             * Verified Contributor Count
             * @default 0
             */
            verified_contributor_count: number;
            /** Overview */
            overview?: string | null;
            /** Website Url */
            website_url?: string | null;
            /** Logo Url */
            logo_url?: string | null;
            /**
             * Major Count
             * @default 0
             */
            major_count: number;
            /**
             * Course Count
             * @default 0
             */
            course_count: number;
            /**
             * Question Count
             * @default 0
             */
            question_count: number;
            /**
             * Is Saved
             * @default false
             */
            is_saved: boolean;
            institution_level?: components["schemas"]["InstitutionLevel"] | null;
            control?: components["schemas"]["InstitutionControl"] | null;
            /** @default open */
            operating_status: components["schemas"]["OperatingStatus"];
        };
        /** UniversityCounts */
        UniversityCounts: {
            /** Verified Contributors */
            verified_contributors: number;
            /** Questions */
            questions: number;
            /** Courses */
            courses: number;
        };
        /** UniversityDetail */
        UniversityDetail: {
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /** Slug */
            slug: string;
            /** Name */
            name: string;
            /** Short Name */
            short_name?: string | null;
            /** City */
            city?: string | null;
            /** State */
            state?: string | null;
            /** Country */
            country: string;
            /** Website Url */
            website_url?: string | null;
            /** Overview */
            overview?: string | null;
            /** Logo Url */
            logo_url?: string | null;
            data_source: components["schemas"]["DataSource"];
            /** Source Url */
            source_url?: string | null;
            /** Is Active */
            is_active: boolean;
            /** Accepted Email Domains */
            accepted_email_domains: string[];
            /** Majors */
            majors: components["schemas"]["MajorRef"][];
            counts: components["schemas"]["UniversityCounts"];
            /**
             * Is Saved
             * @default false
             */
            is_saved: boolean;
            my_membership?: components["schemas"]["MembershipOut"] | null;
            institution_level?: components["schemas"]["InstitutionLevel"] | null;
            control?: components["schemas"]["InstitutionControl"] | null;
            /** @default open */
            operating_status: components["schemas"]["OperatingStatus"];
            /** Closed On */
            closed_on?: string | null;
            /**
             * Aliases
             * @default []
             */
            aliases: string[];
            /**
             * Designations
             * @default []
             */
            designations: string[];
            group?: components["schemas"]["InstitutionGroupRef"] | null;
            source?: components["schemas"]["InstitutionSource"] | null;
        };
        /**
         * UniversityProgramsOut
         * @description Official programs, with their source. A program here had awards reported for
         *     ``award_year``; that isn't a statement that it admits students now.
         */
        UniversityProgramsOut: {
            /** Source Release */
            source_release: string | null;
            /** Award Year */
            award_year: string | null;
            /**
             * Source
             * @default IPEDS Completions, National Center for Education Statistics
             */
            source: string;
            /** Total */
            total: number;
            /** Items */
            items: components["schemas"]["ProgramOut"][];
        };
        /** UniversityRef */
        UniversityRef: {
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /** Slug */
            slug: string;
            /** Name */
            name: string;
            /** Short Name */
            short_name?: string | null;
        };
        /**
         * UniversitySuggestionCreate
         * @description Suggest a missing university. It stays hidden until an admin reviews it, but the
         *     suggester can add their own affiliation with it right away.
         */
        UniversitySuggestionCreate: {
            /** Name */
            name: string;
            /** City */
            city?: string | null;
            /** State */
            state?: string | null;
            /** Country */
            country: string;
            /** Website Url */
            website_url?: string | null;
        };
        /** UnreadCount */
        UnreadCount: {
            /** Count */
            count: number;
        };
        /** UnreadMessages */
        UnreadMessages: {
            /** Unread Conversations */
            unread_conversations: number;
            /** Unread Messages */
            unread_messages: number;
        };
        /** UserCourseRef */
        UserCourseRef: {
            course: components["schemas"]["CourseRef"];
            status: components["schemas"]["CourseStatus"];
            /** Term */
            term?: string | null;
        };
        /**
         * UserRole
         * @enum {string}
         */
        UserRole: "user" | "moderator" | "admin";
        /**
         * UserStatus
         * @enum {string}
         */
        UserStatus: "active" | "restricted" | "suspended";
        /**
         * UserSummary
         * @description Minimal, privacy-safe representation of a member for authenticated surfaces.
         *
         *     ``masked`` = the member is unavailable to this viewer (blocked, suspended or hidden); render
         *     the placeholder name without a profile link.
         */
        UserSummary: {
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /** Display Name */
            display_name: string;
            /** Headline */
            headline?: string | null;
            /**
             * Is Demo
             * @default false
             */
            is_demo: boolean;
            /**
             * Masked
             * @default false
             */
            masked: boolean;
            affiliation?: components["schemas"]["AffiliationBadge"] | null;
        };
        /**
         * VerificationAvailability
         * @description Whether members can start or confirm a school-email verification right now (D4c-2).
         */
        VerificationAvailability: {
            /** Paused */
            paused: boolean;
        };
        /**
         * VerificationConfirm
         * @description Either the emailed link ``token``, or ``verification_id`` plus the 6-digit ``code``.
         */
        VerificationConfirm: {
            /** Token */
            token?: string | null;
            /** Verification Id */
            verification_id?: string | null;
            /** Code */
            code?: string | null;
        };
        /**
         * VerificationDelivery
         * @description Where the code email is (D4e-5). Deliberately coarse: ``undeliverable`` covers a rejected
         *     address, a bounce, a complaint and a suppressed address alike (never which one);
         *     ``not_sent`` is our side (outage, deadline); ``closed``: this code was replaced or used.
         */
        VerificationDelivery: {
            /**
             * Status
             * @enum {string}
             */
            status: "sending" | "delayed" | "sent" | "undeliverable" | "not_sent" | "closed";
        };
        /**
         * VerificationDetail
         * @description The owner's explanation of their own claim (D4c, ``MembershipOut.verification_detail``).
         *     ``verification_status`` keeps its three values; this says *why* a claim isn't trusted.
         * @enum {string}
         */
        VerificationDetail: "verified" | "expired" | "extended" | "pending_review" | "suspended" | "needs_reverification" | "unverified";
        /** VerificationEmailRequest */
        VerificationEmailRequest: {
            /** Email */
            email: string;
        };
        /** VerificationStarted */
        VerificationStarted: {
            /**
             * Verification Id
             * Format: uuid
             */
            verification_id: string;
            /** Masked Email */
            masked_email: string;
            /**
             * Expires At
             * Format: date-time
             */
            expires_at: string;
        };
        /**
         * VerificationStateReason
         * @enum {string}
         */
        VerificationStateReason: "legacy_unreviewed" | "domain_revoked" | "association_revoked" | "needs_fresh_verification" | "staff_restored" | "staff_cleared";
        /**
         * VerificationStatus
         * @description Derived (never stored): computed from membership verification timestamps.
         * @enum {string}
         */
        VerificationStatus: "unverified" | "verified" | "expired";
        /** ViewerContext */
        ViewerContext: {
            /** @default none */
            connection_status: components["schemas"]["ConnectionStatus"];
            /** Connection Id */
            connection_id?: string | null;
            /** Pending Request Id */
            pending_request_id?: string | null;
            request_direction?: components["schemas"]["RequestDirection"] | null;
            /**
             * Is Saved
             * @default false
             */
            is_saved: boolean;
            /**
             * Can Request
             * @default false
             */
            can_request: boolean;
            cannot_request_reason?: components["schemas"]["CannotRequestReason"] | null;
            /**
             * Can Ask Question
             * @default false
             */
            can_ask_question: boolean;
            /**
             * Can Message
             * @default false
             */
            can_message: boolean;
            /** Conversation Id */
            conversation_id?: string | null;
        };
        /** VoteState */
        VoteState: {
            /**
             * Answer Id
             * Format: uuid
             */
            answer_id: string;
            /** Helpful Count */
            helpful_count: number;
            /** Voted */
            voted: boolean;
        };
        /** AuditLogOut */
        AuditLogOut: {
            /**
             * Id
             * Format: uuid
             */
            id: string;
            actor?: components["schemas"]["StaffActor"] | null;
            /** Action */
            action: string;
            /** Target Type */
            target_type?: string | null;
            /** Target Id */
            target_id?: string | null;
            /** Details */
            details?: {
                [key: string]: unknown;
            };
            /** Request Id */
            request_id?: string | null;
            /**
             * Created At
             * Format: date-time
             */
            created_at: string;
        };
        /** CeremonyOptions */
        CeremonyOptions: {
            /**
             * Challenge Id
             * Format: uuid
             */
            challenge_id: string;
            /** Options */
            options: {
                [key: string]: unknown;
            };
        };
        /** CeremonyResult */
        CeremonyResult: {
            /**
             * Challenge Id
             * Format: uuid
             */
            challenge_id: string;
            /** Credential */
            credential: {
                [key: string]: unknown;
            };
        };
        /**
         * ConfirmBody
         * @description Large or destructive steps repeat the release's name ("HD2024 (final)").
         */
        ConfirmBody: {
            /** Confirm */
            confirm: string;
        };
        /** ContentActionCreate */
        ContentActionCreate: {
            action: components["schemas"]["ContentActionType"];
            /** Reason */
            reason: string;
            /** Report Id */
            report_id?: string | null;
        };
        /**
         * ContentActionType
         * @enum {string}
         */
        ContentActionType: "hide" | "remove" | "restore";
        /** CourseRejection */
        CourseRejection: {
            /** Reason */
            reason: string;
        };
        /** DecisionBody */
        DecisionBody: {
            /** Decision */
            decision: string;
            /** Note */
            note?: string | null;
        };
        /** DecisionSummary */
        DecisionSummary: {
            /** Decided */
            decided: number;
        };
        /** DirectoryGroupRef */
        DirectoryGroupRef: {
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /** Name */
            name: string;
            kind: components["schemas"]["InstitutionGroupKind"];
            suggested_kind: components["schemas"]["InstitutionGroupKind"] | null;
        };
        /**
         * DirectoryInstitutionOut
         * @description One institution as staff review it: provenance, publication and any hold.
         */
        DirectoryInstitutionOut: {
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /** Slug */
            slug: string;
            /** Name */
            name: string;
            /** City */
            city: string | null;
            /** State */
            state: string | null;
            /** Website Url */
            website_url: string | null;
            /** Ipeds Unitid */
            ipeds_unitid: number | null;
            data_source: components["schemas"]["DataSource"];
            institution_level: components["schemas"]["InstitutionLevel"] | null;
            control: components["schemas"]["InstitutionControl"] | null;
            operating_status: components["schemas"]["OperatingStatus"];
            /** Closed On */
            closed_on: string | null;
            publication_status: components["schemas"]["PublicationStatus"];
            /** Is Active */
            is_active: boolean;
            /** Published At */
            published_at: string | null;
            /** Source Release */
            source_release: string | null;
            /** Source Imported At */
            source_imported_at: string | null;
            /** Source Validated At */
            source_validated_at: string | null;
            /** Import Run Id */
            import_run_id: string | null;
            /** Aliases */
            aliases: string | null;
            group: components["schemas"]["DirectoryGroupRef"] | null;
            hold: components["schemas"]["InstitutionHold"] | null;
            /** Publication Blockers */
            publication_blockers: string[];
        };
        /**
         * DomainAssociationScope
         * @enum {string}
         */
        DomainAssociationScope: "institution" | "shared";
        /**
         * DomainAssociationStatus
         * @description proposed → approved | removed; approved → removed | revoked. ``revoked`` means the
         *     association was wrong and suspends verifications made through it.
         * @enum {string}
         */
        DomainAssociationStatus: "proposed" | "approved" | "removed" | "revoked";
        /** DomainCreate */
        DomainCreate: {
            /** Domain */
            domain: string;
            /** University Id */
            university_id?: string | null;
        };
        /** DomainEventOut */
        DomainEventOut: {
            /**
             * Id
             * Format: uuid
             */
            id: string;
            event: components["schemas"]["DomainEventType"];
            /** University Id */
            university_id?: string | null;
            /** From Status */
            from_status?: string | null;
            /** To Status */
            to_status?: string | null;
            /** Reason */
            reason?: string | null;
            /** Affected Count */
            affected_count?: number | null;
            /** Actor Id */
            actor_id?: string | null;
            /** Actor Role */
            actor_role?: string | null;
            /** Request Id */
            request_id?: string | null;
            /**
             * Created At
             * Format: date-time
             */
            created_at: string;
        };
        /**
         * DomainEventType
         * @enum {string}
         */
        DomainEventType: "discovered" | "rediscovered" | "review_started" | "approved" | "rejected" | "reopened" | "retired" | "revoked" | "association_proposed" | "association_approved" | "association_removed" | "association_revoked" | "evidence_added" | "subdomains_changed" | "verifications_suspended" | "verifications_restored" | "verification_restored" | "verification_cleared" | "reconsidered";
        /**
         * DomainEvidenceKind
         * @enum {string}
         */
        DomainEvidenceKind: "student_it_documentation" | "institutional_confirmation" | "edu_registration" | "dns_mx" | "website_match" | "other";
        /** DomainLinkOut */
        DomainLinkOut: {
            /**
             * University Id
             * Format: uuid
             */
            university_id: string;
            /** University Name */
            university_name: string;
            /** University Slug */
            university_slug: string;
            scope: components["schemas"]["DomainAssociationScope"];
            /** Group Id */
            group_id?: string | null;
            /** Group Name */
            group_name?: string | null;
            status: components["schemas"]["DomainAssociationStatus"];
            /** Status Reason */
            status_reason?: string | null;
            /** Approved At */
            approved_at?: string | null;
            /** Ended At */
            ended_at?: string | null;
            /**
             * Created At
             * Format: date-time
             */
            created_at: string;
            /**
             * Proposed By Import
             * @default false
             */
            proposed_by_import: boolean;
        };
        /**
         * DomainRequestDecision
         * @enum {string}
         */
        DomainRequestDecision: "approved" | "already_known" | "not_institutional" | "insufficient_evidence" | "consumer_provider";
        /** DomainRequestDecisionIn */
        DomainRequestDecisionIn: {
            /** Domain */
            domain: string;
            /**
             * University Id
             * Format: uuid
             */
            university_id: string;
            /** Accepted */
            accepted: boolean;
            decision: components["schemas"]["DomainRequestDecision"];
        };
        /** DomainRequestGroupOut */
        DomainRequestGroupOut: {
            /** Domain */
            domain: string;
            /**
             * University Id
             * Format: uuid
             */
            university_id: string;
            /** University Name */
            university_name: string;
            /** Email Domain Id */
            email_domain_id?: string | null;
            candidate_status?: components["schemas"]["EmailDomainStatus"] | null;
            /**
             * Reconsideration
             * @default false
             */
            reconsideration: boolean;
            /** Requests */
            requests?: number | null;
            /** Few Requests */
            few_requests: boolean;
            /**
             * First Requested At
             * Format: date-time
             */
            first_requested_at: string;
            /**
             * Last Requested At
             * Format: date-time
             */
            last_requested_at: string;
        };
        /**
         * DomainRequestStatus
         * @enum {string}
         */
        DomainRequestStatus: "open" | "accepted" | "declined" | "withdrawn";
        /** EmailDeliveryHealth */
        EmailDeliveryHealth: {
            /** Queued */
            queued: number;
            /** Oldest Queued Seconds */
            oldest_queued_seconds: number;
            /** Retrying */
            retrying: number;
            /** Repeated Temporary */
            repeated_temporary: number;
            /** Provider Authentication Failures */
            provider_authentication_failures: number;
            /** Last Hour */
            last_hour: {
                [key: string]: number;
            };
            /** Sent Last 15 Minutes */
            sent_last_15_minutes: number;
            /** Latency P50 Seconds */
            latency_p50_seconds: number | null;
            /** Latency P95 Seconds */
            latency_p95_seconds: number | null;
            /** Sent 7 Days */
            sent_7_days: number;
            /** Hard Bounces 7 Days */
            hard_bounces_7_days: number;
            /** Soft Bounces 7 Days */
            soft_bounces_7_days: number;
            /** Complaints 7 Days */
            complaints_7_days: number;
            /** Stale Events 7 Days */
            stale_events_7_days: number;
            /** Foreign Events 7 Days */
            foreign_events_7_days: number;
            /** Undecryptable Last Day */
            undecryptable_last_day: number;
            /** Queued Under Missing Key */
            queued_under_missing_key: number;
            /** Suppressions Under Missing Key */
            suppressions_under_missing_key: number;
            /** Complaint Rate */
            complaint_rate: number | null;
            /** Hard Bounce Rate */
            hard_bounce_rate: number | null;
            /** Alerts */
            alerts: string[];
            /** Verification Paused */
            verification_paused: boolean;
        };
        /** EmailDomainDetail */
        EmailDomainDetail: {
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /** Domain */
            domain: string;
            status: components["schemas"]["EmailDomainStatus"];
            source: components["schemas"]["EmailDomainSource"];
            /** Allow Subdomains */
            allow_subdomains: boolean;
            /**
             * Created At
             * Format: date-time
             */
            created_at: string;
            /** Status Changed At */
            status_changed_at?: string | null;
            /** Links */
            links: number;
            /** Approved Links */
            approved_links: number;
            /** Shared */
            shared: boolean;
            /** Evidence */
            evidence: number;
            /** Qualifying Evidence */
            qualifying_evidence: number;
            /** Has Open Requests */
            has_open_requests: boolean;
            /** Open Requests */
            open_requests?: number | null;
            /** Status Reason */
            status_reason?: string | null;
            /** Approved At */
            approved_at?: string | null;
            /** Retired At */
            retired_at?: string | null;
            /** Revoked At */
            revoked_at?: string | null;
            /** Import Run Id */
            import_run_id?: string | null;
            /** Dismissed By Import */
            dismissed_by_import: boolean;
            /**
             * Rediscovered
             * @default false
             */
            rediscovered: boolean;
            /**
             * Previously Rejected
             * @default false
             */
            previously_rejected: boolean;
            /** Link Details */
            link_details: components["schemas"]["DomainLinkOut"][];
            /** Evidence Items */
            evidence_items: components["schemas"]["EvidenceOut"][];
            /** Events */
            events: components["schemas"]["DomainEventOut"][];
            /** Verifications */
            verifications: {
                [key: string]: number;
            };
        };
        /**
         * EmailDomainSource
         * @enum {string}
         */
        EmailDomainSource: "ipeds_website" | "staff" | "member_request" | "legacy" | "demo_seed";
        /**
         * EmailDomainStatus
         * @description Lifecycle of a domain. Only ``approved`` is accepted for verification.
         *
         *     discovered → pending_review | rejected (dismissed, D3-6); pending_review → approved | rejected;
         *     rejected → pending_review;
         *     approved → retired | revoked. ``retired`` and ``revoked`` are final.
         * @enum {string}
         */
        EmailDomainStatus: "discovered" | "pending_review" | "approved" | "rejected" | "retired" | "revoked";
        /** EmailDomainSummary */
        EmailDomainSummary: {
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /** Domain */
            domain: string;
            status: components["schemas"]["EmailDomainStatus"];
            source: components["schemas"]["EmailDomainSource"];
            /** Allow Subdomains */
            allow_subdomains: boolean;
            /**
             * Created At
             * Format: date-time
             */
            created_at: string;
            /** Status Changed At */
            status_changed_at?: string | null;
            /** Links */
            links: number;
            /** Approved Links */
            approved_links: number;
            /** Shared */
            shared: boolean;
            /** Evidence */
            evidence: number;
            /** Qualifying Evidence */
            qualifying_evidence: number;
            /** Has Open Requests */
            has_open_requests: boolean;
            /** Open Requests */
            open_requests?: number | null;
        };
        /** EnrollFinish */
        EnrollFinish: {
            /**
             * Challenge Id
             * Format: uuid
             */
            challenge_id: string;
            /** Credential */
            credential: {
                [key: string]: unknown;
            };
            /** Token */
            token: string;
            /** Label */
            label?: string | null;
        };
        /** EnrollStart */
        EnrollStart: {
            /** Token */
            token: string;
        };
        /**
         * EvidenceAccess
         * @description Why you need to read the reported messages (kept in the audit log).
         */
        EvidenceAccess: {
            /** Reason */
            reason: string;
        };
        /** EvidenceCreate */
        EvidenceCreate: {
            kind: components["schemas"]["DomainEvidenceKind"];
            /** Reference */
            reference: string;
            /**
             * Captured At
             * Format: date-time
             */
            captured_at: string;
            /** Summary */
            summary?: string | null;
            /** University Id */
            university_id?: string | null;
            /** Group Id */
            group_id?: string | null;
            /** Supersedes Id */
            supersedes_id?: string | null;
        };
        /** EvidenceMessage */
        EvidenceMessage: {
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /** Seq */
            seq: number;
            /** Body */
            body: string;
            /**
             * Sent At
             * Format: date-time
             */
            sent_at: string;
        };
        /** EvidenceOut */
        EvidenceOut: {
            /**
             * Id
             * Format: uuid
             */
            id: string;
            kind: components["schemas"]["DomainEvidenceKind"];
            /** Qualifies */
            qualifies: boolean;
            /** Reference */
            reference: string;
            /**
             * Captured At
             * Format: date-time
             */
            captured_at: string;
            /** Summary */
            summary?: string | null;
            /** University Id */
            university_id?: string | null;
            /** Group Id */
            group_id?: string | null;
            /** Supersedes Id */
            supersedes_id?: string | null;
            /** Superseded */
            superseded: boolean;
            /** Added By Id */
            added_by_id?: string | null;
            /**
             * Created At
             * Format: date-time
             */
            created_at: string;
        };
        /** GroupKindUpdate */
        GroupKindUpdate: {
            kind: components["schemas"]["InstitutionGroupKind"];
            /** Reason */
            reason: string;
        };
        /**
         * ImpactOut
         * @description What retiring or revoking would touch (counts only).
         */
        ImpactOut: {
            /**
             * Domain Id
             * Format: uuid
             */
            domain_id: string;
            /** University Id */
            university_id?: string | null;
            /** Live Verifications */
            live_verifications: number;
            /** By Institution */
            by_institution: {
                [key: string]: number;
            };
            /** Preview Token */
            preview_token: string;
        };
        /**
         * ImportJobOut
         * @description An apply or rollback running in the background: poll until it isn't ``running``.
         */
        ImportJobOut: {
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /** Kind */
            kind: string;
            /**
             * Run Id
             * Format: uuid
             */
            run_id: string;
            /** Result Run Id */
            result_run_id: string | null;
            /** Status */
            status: string;
            /** Requested By Id */
            requested_by_id: string | null;
            /**
             * Started At
             * Format: date-time
             */
            started_at: string;
            /** Finished At */
            finished_at: string | null;
            /** Error Code */
            error_code: string | null;
            /** Error Message */
            error_message: string | null;
            /** Result */
            result: {
                [key: string]: unknown;
            };
        };
        /**
         * ImportRunDetail
         * @description The run's report: what a dry run found, or what an apply did.
         */
        ImportRunDetail: {
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /** Release */
            release: string;
            /** File Name */
            file_name: string;
            /** File Sha256 */
            file_sha256: string;
            /** Row Count */
            row_count: number;
            /** Dry Run */
            dry_run: boolean;
            status: components["schemas"]["ImportRunStatus"];
            /**
             * Started At
             * Format: date-time
             */
            started_at: string;
            /** Started By Id */
            started_by_id: string | null;
            /** Finished At */
            finished_at: string | null;
            /** Rolled Back At */
            rolled_back_at: string | null;
            /** Report */
            report: {
                [key: string]: unknown;
            };
            /**
             * Institutions
             * @default 0
             */
            institutions: number;
            /**
             * Published
             * @default 0
             */
            published: number;
            /**
             * Held
             * @default 0
             */
            held: number;
            /**
             * Validated
             * @default 0
             */
            validated: number;
        };
        /** ImportRunOut */
        ImportRunOut: {
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /** Release */
            release: string;
            /** File Name */
            file_name: string;
            /** File Sha256 */
            file_sha256: string;
            /** Row Count */
            row_count: number;
            /** Dry Run */
            dry_run: boolean;
            status: components["schemas"]["ImportRunStatus"];
            /**
             * Started At
             * Format: date-time
             */
            started_at: string;
            /** Started By Id */
            started_by_id: string | null;
            /** Finished At */
            finished_at: string | null;
            /** Rolled Back At */
            rolled_back_at: string | null;
        };
        /**
         * ImportRunStatus
         * @enum {string}
         */
        ImportRunStatus: "running" | "applied" | "failed" | "rolled_back" | "dry_run";
        /** InstitutionGroupOut */
        InstitutionGroupOut: {
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /** Name */
            name: string;
            kind: components["schemas"]["InstitutionGroupKind"];
            suggested_kind?: components["schemas"]["InstitutionGroupKind"] | null;
            /** Ipeds System Code */
            ipeds_system_code?: string | null;
            /** Members */
            members: number;
        };
        /** InstitutionHold */
        InstitutionHold: {
            /** Reason */
            reason: string;
            /**
             * At
             * Format: date-time
             */
            at: string;
            /** By Id */
            by_id: string | null;
        };
        /** LinkCreate */
        LinkCreate: {
            /**
             * University Id
             * Format: uuid
             */
            university_id: string;
            /** @default institution */
            scope: components["schemas"]["DomainAssociationScope"];
            /** Group Id */
            group_id?: string | null;
        };
        /**
         * MessageEvidence
         * @description Exactly the messages the reporter chose to share, as they were when reported.
         */
        MessageEvidence: {
            /**
             * Conversation Id
             * Format: uuid
             */
            conversation_id: string;
            /** Reported Member Name */
            reported_member_name?: string | null;
            /** Messages */
            messages: components["schemas"]["EvidenceMessage"][];
            /** Captured At */
            captured_at?: string | null;
        };
        /** ModerationActionOut */
        ModerationActionOut: {
            /**
             * Id
             * Format: uuid
             */
            id: string;
            action: components["schemas"]["ModerationActionType"];
            moderator?: components["schemas"]["StaffActor"] | null;
            /** Target Type */
            target_type: string;
            /**
             * Target Id
             * Format: uuid
             */
            target_id: string;
            target_user?: components["schemas"]["StaffUserRef"] | null;
            /** Report Id */
            report_id?: string | null;
            /** Reason */
            reason?: string | null;
            /** Expires At */
            expires_at?: string | null;
            /**
             * Created At
             * Format: date-time
             */
            created_at: string;
        };
        /**
         * ModerationActionType
         * @enum {string}
         */
        ModerationActionType: "hide_content" | "remove_content" | "restore_content" | "warn_user" | "restrict_user" | "suspend_user" | "disable_user" | "reinstate_user" | "resolve_report" | "dismiss_report" | "change_role" | "revoke_verification" | "approve_catalog_item" | "reject_catalog_item";
        /** ModerationOverview */
        ModerationOverview: {
            /** Open Reports */
            open_reports: number;
            /** In Review Reports */
            in_review_reports: number;
            /** Resolved Last 7 Days */
            resolved_last_7_days: number;
            /** Actions Last 7 Days */
            actions_last_7_days: number;
            /** Recent Actions */
            recent_actions: components["schemas"]["ModerationActionOut"][];
        };
        /** Page[AuditLogOut] */
        Page_AuditLogOut_: {
            /** Items */
            items: components["schemas"]["AuditLogOut"][];
            /** Total */
            total: number;
            /** Limit */
            limit: number;
            /** Offset */
            offset: number;
        };
        /** Page[DirectoryInstitutionOut] */
        Page_DirectoryInstitutionOut_: {
            /** Items */
            items: components["schemas"]["DirectoryInstitutionOut"][];
            /** Total */
            total: number;
            /** Limit */
            limit: number;
            /** Offset */
            offset: number;
        };
        /** Page[DomainRequestGroupOut] */
        Page_DomainRequestGroupOut_: {
            /** Items */
            items: components["schemas"]["DomainRequestGroupOut"][];
            /** Total */
            total: number;
            /** Limit */
            limit: number;
            /** Offset */
            offset: number;
        };
        /** Page[EmailDomainSummary] */
        Page_EmailDomainSummary_: {
            /** Items */
            items: components["schemas"]["EmailDomainSummary"][];
            /** Total */
            total: number;
            /** Limit */
            limit: number;
            /** Offset */
            offset: number;
        };
        /** Page[ImportRunOut] */
        Page_ImportRunOut_: {
            /** Items */
            items: components["schemas"]["ImportRunOut"][];
            /** Total */
            total: number;
            /** Limit */
            limit: number;
            /** Offset */
            offset: number;
        };
        /** Page[InstitutionGroupOut] */
        Page_InstitutionGroupOut_: {
            /** Items */
            items: components["schemas"]["InstitutionGroupOut"][];
            /** Total */
            total: number;
            /** Limit */
            limit: number;
            /** Offset */
            offset: number;
        };
        /** Page[ModerationActionOut] */
        Page_ModerationActionOut_: {
            /** Items */
            items: components["schemas"]["ModerationActionOut"][];
            /** Total */
            total: number;
            /** Limit */
            limit: number;
            /** Offset */
            offset: number;
        };
        /** Page[PendingCourseOut] */
        Page_PendingCourseOut_: {
            /** Items */
            items: components["schemas"]["PendingCourseOut"][];
            /** Total */
            total: number;
            /** Limit */
            limit: number;
            /** Offset */
            offset: number;
        };
        /** Page[ReportCard] */
        Page_ReportCard_: {
            /** Items */
            items: components["schemas"]["ReportCard"][];
            /** Total */
            total: number;
            /** Limit */
            limit: number;
            /** Offset */
            offset: number;
        };
        /** Page[StaffInstitutionOut] */
        Page_StaffInstitutionOut_: {
            /** Items */
            items: components["schemas"]["StaffInstitutionOut"][];
            /** Total */
            total: number;
            /** Limit */
            limit: number;
            /** Offset */
            offset: number;
        };
        /** Page[StaffUserRef] */
        Page_StaffUserRef_: {
            /** Items */
            items: components["schemas"]["StaffUserRef"][];
            /** Total */
            total: number;
            /** Limit */
            limit: number;
            /** Offset */
            offset: number;
        };
        /** Page[VerificationReviewOut] */
        Page_VerificationReviewOut_: {
            /** Items */
            items: components["schemas"]["VerificationReviewOut"][];
            /** Total */
            total: number;
            /** Limit */
            limit: number;
            /** Offset */
            offset: number;
        };
        /**
         * PendingCourseOut
         * @description A member-submitted course waiting for a moderator.
         */
        PendingCourseOut: {
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /** Code */
            code: string;
            /** Title */
            title: string;
            /**
             * University Id
             * Format: uuid
             */
            university_id: string;
            /** University Name */
            university_name: string;
            /** University Slug */
            university_slug: string;
            /** Members Listing */
            members_listing: number;
            /**
             * Submitted At
             * Format: date-time
             */
            submitted_at: string;
        };
        /** ProgramCountsOut */
        ProgramCountsOut: {
            /** Counts */
            counts: {
                [key: string]: number;
            };
        };
        /** ProgramPreviewOut */
        ProgramPreviewOut: {
            /** Would Publish */
            would_publish: number;
            /** Institutions */
            institutions: number;
            /** Held Institutions */
            held_institutions: number;
            /** Review Complete */
            review_complete: boolean;
            /** Missing */
            missing: number[];
            /** Preview Token */
            preview_token: string;
        };
        /** ProgramReviewOut */
        ProgramReviewOut: {
            /** Total */
            total: number;
            /** Decided */
            decided: number;
            /** Accepted */
            accepted: number;
            /** Held */
            held: number;
            /** Complete */
            complete: boolean;
            /** Items */
            items: components["schemas"]["ProgramSampleOut"][];
        };
        /**
         * ProgramRunDetail
         * @description A program import run, its report, and where its rows stand now.
         */
        ProgramRunDetail: {
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /** Release */
            release: string;
            /** File Name */
            file_name: string;
            /** File Sha256 */
            file_sha256: string;
            /** Row Count */
            row_count: number;
            /** Dry Run */
            dry_run: boolean;
            status: components["schemas"]["ImportRunStatus"];
            /**
             * Started At
             * Format: date-time
             */
            started_at: string;
            /** Started By Id */
            started_by_id: string | null;
            /** Finished At */
            finished_at: string | null;
            /** Rolled Back At */
            rolled_back_at: string | null;
            /** Report */
            report: {
                [key: string]: unknown;
            };
            /**
             * Drafts
             * @default 0
             */
            drafts: number;
            /**
             * Published
             * @default 0
             */
            published: number;
            /**
             * Withdrawn
             * @default 0
             */
            withdrawn: number;
        };
        /**
         * ProgramSampleOut
         * @description One sampled institution's program list as the release reports it, and the decision.
         */
        ProgramSampleOut: {
            /** Unitid */
            unitid: number;
            /** Name */
            name: string | null;
            /** Picked As */
            picked_as: string | null;
            /** Programs */
            programs: number;
            /** Undergraduate */
            undergraduate: number;
            /** University Id */
            university_id?: string | null;
            /** Decision */
            decision?: string | null;
            /** Note */
            note?: string | null;
            /** Reviewer Id */
            reviewer_id?: string | null;
            /** Decided At */
            decided_at?: string | null;
        };
        /**
         * PublicationPreview
         * @description What publishing a run would do now. Publishing repeats ``preview_token``: if anything that
         *     decides the publication changed since, it's refused.
         */
        PublicationPreview: {
            /** Would Publish */
            would_publish: number;
            /** Blocked */
            blocked: number;
            /** Held */
            held: number;
            /** Review Complete */
            review_complete: boolean;
            /** Preview Token */
            preview_token: string;
        };
        /**
         * PublicationStatus
         * @description Approval state of a directory record. Only ``published`` records can be active.
         * @enum {string}
         */
        PublicationStatus: "draft" | "published" | "withdrawn";
        /**
         * PublishRunBody
         * @description And the token of the preview that was reviewed.
         */
        PublishRunBody: {
            /** Confirm */
            confirm: string;
            /** Preview Token */
            preview_token: string;
        };
        /** PublishRunOut */
        PublishRunOut: {
            /** Published */
            published: number;
        };
        /** ReasonBody */
        ReasonBody: {
            /** Reason */
            reason: string;
        };
        /** ReportCard */
        ReportCard: {
            /**
             * Id
             * Format: uuid
             */
            id: string;
            target_type: components["schemas"]["ReportTargetType"];
            /**
             * Target Id
             * Format: uuid
             */
            target_id: string;
            reason: components["schemas"]["ReportReason"];
            status: components["schemas"]["ReportStatus"];
            reporter?: components["schemas"]["StaffUserRef"] | null;
            target_user?: components["schemas"]["StaffUserRef"] | null;
            /**
             * Note Count
             * @default 0
             */
            note_count: number;
            /**
             * Created At
             * Format: date-time
             */
            created_at: string;
            /**
             * Updated At
             * Format: date-time
             */
            updated_at: string;
        };
        /** ReportDecision */
        ReportDecision: {
            decision: components["schemas"]["ReportDecisionType"];
            /** Reason */
            reason: string;
            /** Duration Days */
            duration_days?: number | null;
        };
        /** ReportDecisionResult */
        ReportDecisionResult: {
            status: components["schemas"]["ReportStatus"];
        };
        /**
         * ReportDecisionType
         * @enum {string}
         */
        ReportDecisionType: "dismiss" | "no_action" | "warn" | "restrict" | "suspend" | "disable" | "hide_content" | "remove_content";
        /** ReportDetail */
        ReportDetail: {
            /**
             * Id
             * Format: uuid
             */
            id: string;
            target_type: components["schemas"]["ReportTargetType"];
            /**
             * Target Id
             * Format: uuid
             */
            target_id: string;
            reason: components["schemas"]["ReportReason"];
            status: components["schemas"]["ReportStatus"];
            reporter?: components["schemas"]["StaffUserRef"] | null;
            target_user?: components["schemas"]["StaffUserRef"] | null;
            /**
             * Note Count
             * @default 0
             */
            note_count: number;
            /**
             * Created At
             * Format: date-time
             */
            created_at: string;
            /**
             * Updated At
             * Format: date-time
             */
            updated_at: string;
            /** Details */
            details?: string | null;
            /** Evidence */
            evidence?: {
                [key: string]: unknown;
            };
            content?: components["schemas"]["ReportedContent"] | null;
            /** Resolution Note */
            resolution_note?: string | null;
            /** Resolved At */
            resolved_at?: string | null;
            resolved_by?: components["schemas"]["StaffActor"] | null;
            /** Notes */
            notes?: components["schemas"]["ReportNoteOut"][];
            /** Actions */
            actions?: components["schemas"]["ModerationActionOut"][];
            /** Target History */
            target_history?: components["schemas"]["ModerationActionOut"][];
            /**
             * Target Open Reports
             * @default 0
             */
            target_open_reports: number;
            /**
             * Target Total Reports
             * @default 0
             */
            target_total_reports: number;
        };
        /** ReportNoteCreate */
        ReportNoteCreate: {
            /** Body */
            body: string;
        };
        /** ReportNoteOut */
        ReportNoteOut: {
            /**
             * Id
             * Format: uuid
             */
            id: string;
            author: components["schemas"]["StaffActor"];
            /** Body */
            body: string;
            /**
             * Created At
             * Format: date-time
             */
            created_at: string;
        };
        /**
         * ReportStatus
         * @description open -> in_review (a moderator is looking) -> resolved | resolved_no_action | dismissed;
         *     in_review -> open releases it. The three outcomes are final.
         * @enum {string}
         */
        ReportStatus: "open" | "in_review" | "resolved" | "resolved_no_action" | "dismissed";
        /**
         * ReportStatusUpdate
         * @description Start reviewing (``in_review``) or release a report back to the queue (``open``).
         */
        ReportStatusUpdate: {
            /**
             * Status
             * @enum {string}
             */
            status: "in_review" | "open";
        };
        /**
         * ReportedContent
         * @description Current state of a reported question or answer (the evidence is the snapshot).
         */
        ReportedContent: {
            /**
             * Content Type
             * @enum {string}
             */
            content_type: "question" | "answer";
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /**
             * Question Id
             * Format: uuid
             */
            question_id: string;
            status: components["schemas"]["ContentStatus"];
            /**
             * Deleted
             * @default false
             */
            deleted: boolean;
            /**
             * Is Accepted
             * @default false
             */
            is_accepted: boolean;
        };
        /** RestoreSummary */
        RestoreSummary: {
            /** Restored */
            restored: number;
            /** Needs Fresh Verification */
            needs_fresh_verification: number;
        };
        /** RetireBody */
        RetireBody: {
            /** Reason */
            reason: string;
            /** Preview Token */
            preview_token?: string | null;
        };
        /** ReviewOut */
        ReviewOut: {
            /** Total */
            total: number;
            /** Decided */
            decided: number;
            /** Accepted */
            accepted: number;
            /** Held */
            held: number;
            /** Complete */
            complete: boolean;
            /** Items */
            items: components["schemas"]["SampleDecisionOut"][];
        };
        /**
         * RevokeBody
         * @description Revocation needs the exact domain name typed back and a current impact preview (D4b-2).
         */
        RevokeBody: {
            /** Reason */
            reason: string;
            /** Confirm Domain */
            confirm_domain: string;
            /** Preview Token */
            preview_token: string;
        };
        /** RoleUpdate */
        RoleUpdate: {
            role: components["schemas"]["UserRole"];
        };
        /**
         * SampleDecisionOut
         * @description One sampled institution as the release reports it, and the reviewer's decision.
         */
        SampleDecisionOut: {
            /** Unitid */
            unitid: number;
            /** Name */
            name: string | null;
            /** City */
            city: string | null;
            /** State */
            state: string | null;
            /** Website */
            website: string | null;
            /** Sector */
            sector: string | null;
            /** Aliases */
            aliases: string | null;
            /** System */
            system: string | null;
            /** Picked As */
            picked_as: string | null;
            /** Decision */
            decision: string | null;
            /** Note */
            note: string | null;
            /** Reviewer Id */
            reviewer_id: string | null;
            /** Decided At */
            decided_at: string | null;
        };
        /** SignInStart */
        SignInStart: {
            /** Email */
            email: string;
        };
        /**
         * StaffActor
         * @description Who performed a staff action (role snapshot at the time; survives account deletion).
         */
        StaffActor: {
            /** Id */
            id?: string | null;
            /** Display Name */
            display_name?: string | null;
            /** Role */
            role?: string | null;
        };
        /**
         * StaffInstitutionOut
         * @description Staff institution search (D4b-3): includes unpublished drafts, minimal fields.
         */
        StaffInstitutionOut: {
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /** Name */
            name: string;
            /** City */
            city?: string | null;
            /** State */
            state?: string | null;
            /** Ipeds Unitid */
            ipeds_unitid?: number | null;
            publication_status: components["schemas"]["PublicationStatus"];
            operating_status: components["schemas"]["OperatingStatus"];
        };
        /** StaffMe */
        StaffMe: {
            /**
             * User Id
             * Format: uuid
             */
            user_id: string;
            /** Email */
            email: string;
            /** Role */
            role: string;
            /** Step Up Fresh */
            step_up_fresh: boolean;
            /** Passkeys */
            passkeys: components["schemas"]["StaffPasskey"][];
        };
        /** StaffPasskey */
        StaffPasskey: {
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /** Label */
            label: string | null;
            /**
             * Created At
             * Format: date-time
             */
            created_at: string;
            /** Last Used At */
            last_used_at: string | null;
        };
        /** StaffUserDetail */
        StaffUserDetail: {
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /** Display Name */
            display_name?: string | null;
            /** Email Masked */
            email_masked?: string | null;
            role?: components["schemas"]["UserRole"] | null;
            status?: components["schemas"]["UserStatus"] | null;
            /** Status Until */
            status_until?: string | null;
            /**
             * Is Demo
             * @default false
             */
            is_demo: boolean;
            /**
             * Deleted
             * @default false
             */
            deleted: boolean;
            /** Created At */
            created_at?: string | null;
            /**
             * Email Verified
             * @default false
             */
            email_verified: boolean;
            /**
             * Reports Against Open
             * @default 0
             */
            reports_against_open: number;
            /**
             * Reports Against Total
             * @default 0
             */
            reports_against_total: number;
            /**
             * Reports Filed
             * @default 0
             */
            reports_filed: number;
            /** History */
            history?: components["schemas"]["ModerationActionOut"][];
        };
        /**
         * StaffUserRef
         * @description A member as staff see them: real name (never masked), masked email, current status.
         */
        StaffUserRef: {
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /** Display Name */
            display_name?: string | null;
            /** Email Masked */
            email_masked?: string | null;
            role?: components["schemas"]["UserRole"] | null;
            status?: components["schemas"]["UserStatus"] | null;
            /** Status Until */
            status_until?: string | null;
            /**
             * Is Demo
             * @default false
             */
            is_demo: boolean;
            /**
             * Deleted
             * @default false
             */
            deleted: boolean;
        };
        /** SubdomainsBody */
        SubdomainsBody: {
            /** Allow */
            allow: boolean;
        };
        /** SuspensionSummary */
        SuspensionSummary: {
            /** Suspended */
            suspended: number;
        };
        /** UserActionCreate */
        UserActionCreate: {
            action: components["schemas"]["UserActionType"];
            /** Reason */
            reason: string;
            /** Duration Days */
            duration_days?: number | null;
            /** Report Id */
            report_id?: string | null;
        };
        /**
         * UserActionType
         * @enum {string}
         */
        UserActionType: "warn" | "restrict" | "suspend" | "disable" | "reinstate";
        /** ValidateOut */
        ValidateOut: {
            /** Validated */
            validated: number;
        };
        /**
         * VerificationRecordState
         * @description A verification event in the history (``membership_verifications``).
         * @enum {string}
         */
        VerificationRecordState: "trusted" | "pending_domain_review" | "suspended" | "cleared" | "superseded";
        /** VerificationReviewOut */
        VerificationReviewOut: {
            /**
             * Record Id
             * Format: uuid
             */
            record_id: string;
            /**
             * Membership Id
             * Format: uuid
             */
            membership_id: string;
            /**
             * User Id
             * Format: uuid
             */
            user_id: string;
            /** Display Name */
            display_name?: string | null;
            /**
             * University Id
             * Format: uuid
             */
            university_id: string;
            /** University Name */
            university_name: string;
            relationship: components["schemas"]["MembershipRelationship"];
            /** Domain */
            domain: string;
            state: components["schemas"]["VerificationRecordState"];
            state_reason?: components["schemas"]["VerificationStateReason"] | null;
            /**
             * Verified At
             * Format: date-time
             */
            verified_at: string;
            /** Expires At */
            expires_at?: string | null;
        };
        /**
         * VerificationSwitchOut
         * @description The school-email verification switch (D4c-2). ``forced``: the environment override is
         *     holding verification off, whatever the administrators' setting says.
         */
        VerificationSwitchOut: {
            /** Paused */
            paused: boolean;
            /** Forced */
            forced: boolean;
            /** Reason */
            reason?: string | null;
            /** Changed At */
            changed_at?: string | null;
            /** Changed By Role */
            changed_by_role?: string | null;
            /** Request Id */
            request_id?: string | null;
        };
        /** VerificationSwitchUpdate */
        VerificationSwitchUpdate: {
            /** Paused */
            paused: boolean;
            /** Reason */
            reason: string;
        };
    };
    responses: never;
    parameters: never;
    requestBodies: never;
    headers: never;
    pathItems: never;
}
export type $defs = Record<string, never>;
export interface operations {
    liveness_health_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HealthOut"];
                };
            };
        };
    };
    readiness_api_v1_health_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HealthOut"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Service Unavailable */
            503: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HealthOut"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    register_api_v1_auth_register_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["RegisterRequest"];
            };
        };
        responses: {
            /** @description Successful Response */
            202: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["AcceptedResponse"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    verify_email_api_v1_auth_verify_email_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["TokenRequest"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Me"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    resend_verification_api_v1_auth_resend_verification_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            202: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["AcceptedResponse"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    login_api_v1_auth_login_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["LoginRequest"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Me"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    logout_api_v1_auth_logout_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            204: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    me_api_v1_auth_me_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Me"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    forgot_password_api_v1_auth_forgot_password_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ForgotPasswordRequest"];
            };
        };
        responses: {
            /** @description Successful Response */
            202: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["AcceptedResponse"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    reset_password_api_v1_auth_reset_password_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ResetPasswordRequest"];
            };
        };
        responses: {
            /** @description Successful Response */
            204: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    change_password_api_v1_auth_change_password_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ChangePasswordRequest"];
            };
        };
        responses: {
            /** @description Successful Response */
            204: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    change_email_api_v1_auth_change_email_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ChangeEmailRequest"];
            };
        };
        responses: {
            /** @description Successful Response */
            202: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["AcceptedResponse"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    confirm_email_change_api_v1_auth_confirm_email_change_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["TokenRequest"];
            };
        };
        responses: {
            /** @description Successful Response */
            204: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    reauth_api_v1_auth_reauth_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["PasswordConfirmation"];
            };
        };
        responses: {
            /** @description Successful Response */
            204: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    list_sessions_api_v1_auth_sessions_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["SessionOut"][];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    revoke_my_session_api_v1_auth_sessions__session_id__delete: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                session_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            204: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    delete_my_account_api_v1_users_me_delete_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["DeleteAccountRequest"];
            };
        };
        responses: {
            /** @description Successful Response */
            204: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    list_majors_api_v1_majors_get: {
        parameters: {
            query?: {
                /** @description Typeahead text */
                q?: string | null;
                /** @description Page size */
                limit?: number;
                /** @description Items to skip */
                offset?: number;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Page_MajorRef_"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    list_interests_api_v1_interests_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["InterestGroup"][];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    list_skills_api_v1_skills_get: {
        parameters: {
            query?: {
                /** @description Typeahead text */
                q?: string | null;
                /** @description Page size */
                limit?: number;
                /** @description Items to skip */
                offset?: number;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Page_SkillRef_"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    list_courses_api_v1_courses_get: {
        parameters: {
            query?: {
                university_id?: string | null;
                /** @description Typeahead text */
                q?: string | null;
                /** @description Page size */
                limit?: number;
                /** @description Items to skip */
                offset?: number;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Page_CourseOut_"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    create_course_api_v1_courses_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["CourseCreate"];
            };
        };
        responses: {
            /** @description Successful Response */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["CourseOut"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    get_course_api_v1_courses__course_id__get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                course_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["CourseDetail"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    check_email_domain_api_v1_email_domains_check_get: {
        parameters: {
            query: {
                email: string;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["EmailDomainCheck"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    search_universities_api_v1_universities_get: {
        parameters: {
            query?: {
                /** @description Typeahead text */
                q?: string | null;
                country?: string | null;
                state?: string | null;
                major_id?: string | null;
                has_contributors?: boolean;
                /** @description Hide universities I saved (requires sign-in) */
                exclude_saved?: boolean;
                sort?: "relevance" | "name" | "contributors";
                /** @description Highest level offered (official data) */
                level?: components["schemas"]["InstitutionLevel"] | null;
                /** @description Public or private (official data) */
                control?: components["schemas"]["InstitutionControl"] | null;
                /** @description Page size */
                limit?: number;
                /** @description Items to skip */
                offset?: number;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Page_UniversityCard_"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    suggest_university_api_v1_universities_suggestions_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["UniversitySuggestionCreate"];
            };
        };
        responses: {
            /** @description Successful Response */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["UniversityDetail"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    list_saved_universities_api_v1_saved_universities_get: {
        parameters: {
            query?: {
                /** @description Page size */
                limit?: number;
                /** @description Items to skip */
                offset?: number;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Page_UniversityCard_"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    list_university_courses_api_v1_universities__university_id__courses_get: {
        parameters: {
            query?: {
                /** @description Typeahead text */
                q?: string | null;
                /** @description Page size */
                limit?: number;
                /** @description Items to skip */
                offset?: number;
            };
            header?: never;
            path: {
                university_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Page_CourseCard_"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    list_university_programs_api_v1_universities__university_id__programs_get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                university_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["UniversityProgramsOut"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    save_university_api_v1_universities__university_id__save_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                university_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            204: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    unsave_university_api_v1_universities__university_id__save_delete: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                university_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            204: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    get_university_api_v1_universities__slug__get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                slug: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["UniversityDetail"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    list_memberships_api_v1_memberships_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["MembershipOut"][];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    create_membership_api_v1_memberships_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["MembershipCreate"];
            };
        };
        responses: {
            /** @description Successful Response */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["MembershipOut"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    delete_membership_api_v1_memberships__membership_id__delete: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                membership_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            204: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    update_membership_api_v1_memberships__membership_id__patch: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                membership_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["MembershipUpdate"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["MembershipOut"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    start_verification_api_v1_memberships__membership_id__verify_email_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                membership_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["VerificationEmailRequest"];
            };
        };
        responses: {
            /** @description Successful Response */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["VerificationStarted"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    verification_delivery_api_v1_verifications__verification_id__delivery_get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                verification_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["VerificationDelivery"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    confirm_verification_api_v1_verifications_confirm_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["VerificationConfirm"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["MembershipOut"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    request_domain_review_api_v1_domain_requests_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["DomainReviewRequest"];
            };
        };
        responses: {
            /** @description Successful Response */
            202: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["DomainReviewReceived"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    verification_availability_api_v1_verification_availability_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["VerificationAvailability"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    get_my_profile_api_v1_profiles_me_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["OwnProfile"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    update_my_profile_api_v1_profiles_me_patch: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ProfileUpdate"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["OwnProfile"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    replace_my_interests_api_v1_profiles_me_interests_put: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["InterestSelection"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["InterestRef"][];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    replace_my_skills_api_v1_profiles_me_skills_put: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["SkillSelection"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["SkillRef"][];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    list_my_courses_api_v1_profiles_me_courses_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["MyCourse"][];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    replace_my_courses_api_v1_profiles_me_courses_put: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["CourseSelection"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["UserCourseRef"][];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    replace_my_intended_majors_api_v1_profiles_me_intended_majors_put: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["IntendedMajorSelection"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["MajorRef"][];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    get_profile_api_v1_profiles__user_id__get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                user_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["PublicProfile"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    save_profile_api_v1_profiles__user_id__save_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                user_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            204: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    unsave_profile_api_v1_profiles__user_id__save_delete: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                user_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            204: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    list_saved_profiles_api_v1_saved_profiles_get: {
        parameters: {
            query?: {
                /** @description Page size */
                limit?: number;
                /** @description Items to skip */
                offset?: number;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Page_UserSummary_"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    get_preferences_api_v1_preferences_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["PreferencesOut"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    update_preferences_api_v1_preferences_patch: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["PreferencesUpdate"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["PreferencesOut"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    complete_onboarding_api_v1_onboarding_complete_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["OnboardingComplete"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["OwnProfile"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    search_students_api_v1_students_search_get: {
        parameters: {
            query?: {
                university_id?: string | null;
                course_id?: string | null;
                verified_only?: boolean;
                /** @description Name, headline, bio, clubs, projects */
                q?: string | null;
                major_id?: string | null;
                academic_year?: components["schemas"]["AcademicYear"] | null;
                relationship?: components["schemas"]["MembershipRelationship"][] | null;
                /** @description Any of these */
                interest_ids?: string[] | null;
                /** @description Any of these */
                skill_ids?: string[] | null;
                /** @description Any of these */
                goals?: components["schemas"]["ConnectionGoal"][] | null;
                is_transfer?: boolean | null;
                /** @description offering/seeking also match members who chose both */
                mentorship?: components["schemas"]["MentorshipPreference"] | null;
                available_to_help?: boolean | null;
                sort?: components["schemas"]["SearchSort"];
                /** @description Page size */
                limit?: number;
                /** @description Items to skip */
                offset?: number;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Page_StudentCard_"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    recommended_students_api_v1_students_recommendations_get: {
        parameters: {
            query?: {
                university_id?: string | null;
                scope?: components["schemas"]["RecommendationScope"] | null;
                limit?: number;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Recommendations"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    university_students_api_v1_universities__university_id__students_get: {
        parameters: {
            query?: {
                verified_only?: boolean;
                /** @description Name, headline, bio, clubs, projects */
                q?: string | null;
                major_id?: string | null;
                academic_year?: components["schemas"]["AcademicYear"] | null;
                relationship?: components["schemas"]["MembershipRelationship"][] | null;
                /** @description Any of these */
                interest_ids?: string[] | null;
                /** @description Any of these */
                skill_ids?: string[] | null;
                /** @description Any of these */
                goals?: components["schemas"]["ConnectionGoal"][] | null;
                is_transfer?: boolean | null;
                /** @description offering/seeking also match members who chose both */
                mentorship?: components["schemas"]["MentorshipPreference"] | null;
                available_to_help?: boolean | null;
                sort?: components["schemas"]["SearchSort"];
                /** @description Page size */
                limit?: number;
                /** @description Items to skip */
                offset?: number;
            };
            header?: never;
            path: {
                university_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Page_StudentCard_"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    course_students_api_v1_courses__course_id__students_get: {
        parameters: {
            query?: {
                university_id?: string | null;
                verified_only?: boolean;
                /** @description Name, headline, bio, clubs, projects */
                q?: string | null;
                major_id?: string | null;
                academic_year?: components["schemas"]["AcademicYear"] | null;
                relationship?: components["schemas"]["MembershipRelationship"][] | null;
                /** @description Any of these */
                interest_ids?: string[] | null;
                /** @description Any of these */
                skill_ids?: string[] | null;
                /** @description Any of these */
                goals?: components["schemas"]["ConnectionGoal"][] | null;
                is_transfer?: boolean | null;
                /** @description offering/seeking also match members who chose both */
                mentorship?: components["schemas"]["MentorshipPreference"] | null;
                available_to_help?: boolean | null;
                sort?: components["schemas"]["SearchSort"];
                /** @description Page size */
                limit?: number;
                /** @description Items to skip */
                offset?: number;
            };
            header?: never;
            path: {
                course_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Page_StudentCard_"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    list_connection_requests_api_v1_connections_requests_get: {
        parameters: {
            query: {
                direction: components["schemas"]["RequestDirection"];
                /** @description Any of these (default: pending) */
                status?: components["schemas"]["ConnectionRequestStatus"][] | null;
                /** @description Any of these */
                reason?: components["schemas"]["ConnectionReason"][] | null;
                /** @description Page size */
                limit?: number;
                /** @description Items to skip */
                offset?: number;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Page_ConnectionRequestOut_"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    send_connection_request_api_v1_connections_requests_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ConnectionRequestCreate"];
            };
        };
        responses: {
            /** @description Successful Response */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ConnectionRequestOut"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    update_connection_request_api_v1_connections_requests__request_id__patch: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                request_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ConnectionRequestUpdate"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ConnectionRequestOut"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    list_connections_api_v1_connections_get: {
        parameters: {
            query?: {
                /** @description Filter by name */
                q?: string | null;
                /** @description Page size */
                limit?: number;
                /** @description Items to skip */
                offset?: number;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Page_ConnectionOut_"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    get_connection_status_api_v1_connections_status__user_id__get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                user_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ConnectionState"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    remove_connection_api_v1_connections__connection_id__delete: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                connection_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            204: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    list_conversations_api_v1_conversations_get: {
        parameters: {
            query?: {
                /** @description Other member's name */
                q?: string | null;
                cursor?: string | null;
                /** @description Page size */
                limit?: number;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["CursorPage_ConversationSummary_"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    open_conversation_api_v1_conversations_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ConversationOpen"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ConversationDetail"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    unread_count_api_v1_conversations_unread_count_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["UnreadMessages"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    get_conversation_api_v1_conversations__conversation_id__get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                conversation_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ConversationDetail"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    list_messages_api_v1_conversations__conversation_id__messages_get: {
        parameters: {
            query?: {
                before_seq?: number | null;
                after_seq?: number | null;
                /** @description Page size */
                limit?: number;
            };
            header?: never;
            path: {
                conversation_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["CursorPage_MessageOut_"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    send_message_api_v1_conversations__conversation_id__messages_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                conversation_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["MessageCreate"];
            };
        };
        responses: {
            /** @description Retry of a message already stored */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["MessageOut"];
                };
            };
            /** @description Successful Response */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["MessageOut"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    mark_read_api_v1_conversations__conversation_id__read_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                conversation_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ReadRequest"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ReadState"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    list_questions_api_v1_questions_get: {
        parameters: {
            query?: {
                /** @description Words in the title or text */
                q?: string | null;
                university_id?: string | null;
                /** @description University slug */
                university?: string | null;
                category?: components["schemas"]["QuestionCategory"][] | null;
                sort?: components["schemas"]["QuestionSort"] | null;
                unanswered?: boolean;
                mine?: boolean;
                limit?: number;
                offset?: number;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Page_QuestionCard_"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    create_question_api_v1_questions_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["QuestionCreate"];
            };
        };
        responses: {
            /** @description Successful Response */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["QuestionDetail"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    get_question_api_v1_questions__question_id__get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                question_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["QuestionDetail"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    delete_question_api_v1_questions__question_id__delete: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                question_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            204: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    update_question_api_v1_questions__question_id__patch: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                question_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["QuestionUpdate"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["QuestionDetail"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    list_answers_api_v1_questions__question_id__answers_get: {
        parameters: {
            query?: {
                limit?: number;
                offset?: number;
            };
            header?: never;
            path: {
                question_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Page_AnswerOut_"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    create_answer_api_v1_questions__question_id__answers_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                question_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["AnswerCreate"];
            };
        };
        responses: {
            /** @description Successful Response */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["AnswerOut"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    delete_answer_api_v1_answers__answer_id__delete: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                answer_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            204: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    update_answer_api_v1_answers__answer_id__patch: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                answer_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["AnswerUpdate"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["AnswerOut"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    vote_api_v1_answers__answer_id__vote_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                answer_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["VoteState"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    unvote_api_v1_answers__answer_id__vote_delete: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                answer_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["VoteState"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    accept_api_v1_answers__answer_id__accept_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                answer_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["AcceptState"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    unaccept_api_v1_answers__answer_id__accept_delete: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                answer_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["AcceptState"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    save_question_api_v1_questions__question_id__save_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                question_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            204: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    unsave_question_api_v1_questions__question_id__save_delete: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                question_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            204: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    list_saved_questions_api_v1_saved_questions_get: {
        parameters: {
            query?: {
                limit?: number;
                offset?: number;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Page_QuestionCard_"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    contributions_api_v1_profiles__user_id__contributions_get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                user_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Contributions"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    list_notifications_api_v1_notifications_get: {
        parameters: {
            query?: {
                unread_only?: boolean;
                cursor?: string | null;
                limit?: number;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["CursorPage_NotificationOut_"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    get_unread_count_api_v1_notifications_unread_count_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["UnreadCount"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    mark_notification_read_api_v1_notifications__notification_id__read_patch: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                notification_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            204: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    mark_all_notifications_read_api_v1_notifications_read_all_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            204: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    list_blocks_api_v1_blocks_get: {
        parameters: {
            query?: {
                /** @description Page size */
                limit?: number;
                /** @description Items to skip */
                offset?: number;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Page_BlockOut_"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    block_member_api_v1_blocks_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["BlockCreate"];
            };
        };
        responses: {
            /** @description Successful Response */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["BlockOut"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    unblock_member_api_v1_blocks__user_id__delete: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                user_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            204: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    submit_report_api_v1_reports_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ReportCreate"];
            };
        };
        responses: {
            /** @description Successful Response */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ReportReceipt"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    sign_in_options_api_v1_staff_sign_in_options_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["SignInStart"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["CeremonyOptions"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    sign_in_verify_api_v1_staff_sign_in_verify_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["CeremonyResult"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["StaffMe"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    step_up_options_api_v1_staff_step_up_options_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["CeremonyOptions"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    step_up_verify_api_v1_staff_step_up_verify_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["CeremonyResult"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["StaffMe"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    enroll_options_api_v1_staff_enroll_options_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["EnrollStart"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["CeremonyOptions"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    enroll_verify_api_v1_staff_enroll_verify_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["EnrollFinish"];
            };
        };
        responses: {
            /** @description Successful Response */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["StaffPasskey"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    staff_me_api_v1_staff_me_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["StaffMe"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    sign_out_api_v1_staff_sign_out_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            204: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    revoke_passkey_api_v1_staff_passkeys__passkey_id__revoke_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                passkey_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            204: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    get_overview_api_v1_admin_overview_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ModerationOverview"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    list_reports_api_v1_admin_reports_get: {
        parameters: {
            query?: {
                /** @description Any of these */
                status?: components["schemas"]["ReportStatus"][] | null;
                /** @description Any of these */
                reason?: components["schemas"]["ReportReason"][] | null;
                target_user_id?: string | null;
                order?: "newest" | "oldest";
                /** @description Page size */
                limit?: number;
                /** @description Items to skip */
                offset?: number;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Page_ReportCard_"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    get_report_api_v1_admin_reports__report_id__get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                report_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ReportDetail"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    update_report_status_api_v1_admin_reports__report_id__patch: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                report_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ReportStatusUpdate"];
            };
        };
        responses: {
            /** @description Successful Response */
            204: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    view_message_evidence_api_v1_admin_reports__report_id__evidence_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                report_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["EvidenceAccess"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["MessageEvidence"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    moderate_content_api_v1_admin_content__content_type___content_id__actions_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                content_type: "question" | "answer";
                content_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ContentActionCreate"];
            };
        };
        responses: {
            /** @description Successful Response */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ModerationActionOut"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    list_pending_courses_api_v1_admin_courses_pending_get: {
        parameters: {
            query?: {
                /** @description Page size */
                limit?: number;
                /** @description Items to skip */
                offset?: number;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Page_PendingCourseOut_"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    approve_course_api_v1_admin_courses__course_id__approve_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                course_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            204: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    reject_course_api_v1_admin_courses__course_id__reject_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                course_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["CourseRejection"];
            };
        };
        responses: {
            /** @description Successful Response */
            204: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    add_report_note_api_v1_admin_reports__report_id__notes_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                report_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ReportNoteCreate"];
            };
        };
        responses: {
            /** @description Successful Response */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ReportNoteOut"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    decide_report_api_v1_admin_reports__report_id__decision_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                report_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ReportDecision"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ReportDecisionResult"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    list_users_api_v1_admin_users_get: {
        parameters: {
            query?: {
                q?: string | null;
                status?: components["schemas"]["UserStatus"] | null;
                role?: components["schemas"]["UserRole"] | null;
                /** @description Page size */
                limit?: number;
                /** @description Items to skip */
                offset?: number;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Page_StaffUserRef_"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    get_user_api_v1_admin_users__user_id__get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                user_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["StaffUserDetail"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    act_on_user_api_v1_admin_users__user_id__actions_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                user_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["UserActionCreate"];
            };
        };
        responses: {
            /** @description Successful Response */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ModerationActionOut"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    change_role_api_v1_admin_users__user_id__role_patch: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                user_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["RoleUpdate"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["StaffUserRef"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    list_actions_api_v1_admin_moderation_actions_get: {
        parameters: {
            query?: {
                target_user_id?: string | null;
                action?: components["schemas"]["ModerationActionType"] | null;
                /** @description Page size */
                limit?: number;
                /** @description Items to skip */
                offset?: number;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Page_ModerationActionOut_"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    list_audit_logs_api_v1_admin_audit_logs_get: {
        parameters: {
            query?: {
                /** @description Prefix, e.g. user. */
                action?: string | null;
                actor_id?: string | null;
                /** @description Page size */
                limit?: number;
                /** @description Items to skip */
                offset?: number;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Page_AuditLogOut_"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    email_delivery_health_api_v1_admin_email_delivery_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["EmailDeliveryHealth"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    list_email_domains_api_v1_admin_email_domains_get: {
        parameters: {
            query?: {
                status?: components["schemas"]["EmailDomainStatus"] | null;
                source?: components["schemas"]["EmailDomainSource"] | null;
                q?: string | null;
                university_id?: string | null;
                has_requests?: boolean | null;
                /** @description Page size */
                limit?: number;
                /** @description Items to skip */
                offset?: number;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Page_EmailDomainSummary_"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    create_email_domain_api_v1_admin_email_domains_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["DomainCreate"];
            };
        };
        responses: {
            /** @description Successful Response */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["EmailDomainDetail"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    get_email_domain_api_v1_admin_email_domains__domain_id__get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                domain_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["EmailDomainDetail"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    email_domain_impact_api_v1_admin_email_domains__domain_id__impact_get: {
        parameters: {
            query?: {
                university_id?: string | null;
            };
            header?: never;
            path: {
                domain_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ImpactOut"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    start_domain_review_api_v1_admin_email_domains__domain_id__review_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                domain_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["EmailDomainDetail"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    add_domain_evidence_api_v1_admin_email_domains__domain_id__evidence_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                domain_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["EvidenceCreate"];
            };
        };
        responses: {
            /** @description Successful Response */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["EmailDomainDetail"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    approve_email_domain_api_v1_admin_email_domains__domain_id__approve_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                domain_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["EmailDomainDetail"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    reject_email_domain_api_v1_admin_email_domains__domain_id__reject_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                domain_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ReasonBody"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["EmailDomainDetail"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    reopen_email_domain_api_v1_admin_email_domains__domain_id__reopen_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                domain_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["EmailDomainDetail"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    retire_email_domain_api_v1_admin_email_domains__domain_id__retire_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                domain_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["RetireBody"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["EmailDomainDetail"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    revoke_email_domain_api_v1_admin_email_domains__domain_id__revoke_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                domain_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["RevokeBody"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["SuspensionSummary"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    set_domain_subdomains_api_v1_admin_email_domains__domain_id__subdomains_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                domain_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["SubdomainsBody"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["EmailDomainDetail"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    propose_domain_link_api_v1_admin_email_domains__domain_id__links_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                domain_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["LinkCreate"];
            };
        };
        responses: {
            /** @description Successful Response */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["EmailDomainDetail"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    approve_domain_link_api_v1_admin_email_domains__domain_id__links__university_id__approve_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                domain_id: string;
                university_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["RestoreSummary"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    remove_domain_link_api_v1_admin_email_domains__domain_id__links__university_id__remove_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                domain_id: string;
                university_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ReasonBody"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["EmailDomainDetail"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    revoke_domain_link_api_v1_admin_email_domains__domain_id__links__university_id__revoke_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                domain_id: string;
                university_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["RevokeBody"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["SuspensionSummary"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    reconsider_email_domain_api_v1_admin_email_domains__domain_id__reconsider_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                domain_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ReasonBody"];
            };
        };
        responses: {
            /** @description Successful Response */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["EmailDomainDetail"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    search_staff_institutions_api_v1_admin_institutions_get: {
        parameters: {
            query?: {
                q?: string | null;
                include_drafts?: boolean;
                /** @description Page size */
                limit?: number;
                /** @description Items to skip */
                offset?: number;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Page_StaffInstitutionOut_"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    list_domain_requests_api_v1_admin_domain_requests_get: {
        parameters: {
            query?: {
                status?: components["schemas"]["DomainRequestStatus"];
                q?: string | null;
                university_id?: string | null;
                /** @description Page size */
                limit?: number;
                /** @description Items to skip */
                offset?: number;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Page_DomainRequestGroupOut_"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    decide_domain_requests_api_v1_admin_domain_requests_decide_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["DomainRequestDecisionIn"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["DecisionSummary"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    list_verification_reviews_api_v1_admin_verification_reviews_get: {
        parameters: {
            query?: {
                state?: components["schemas"]["VerificationRecordState"];
                restorable?: boolean;
                /** @description Page size */
                limit?: number;
                /** @description Items to skip */
                offset?: number;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Page_VerificationReviewOut_"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    restore_verification_record_api_v1_admin_verification_reviews__record_id__restore_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                record_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            204: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    clear_verification_record_api_v1_admin_verification_reviews__record_id__clear_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                record_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ReasonBody"];
            };
        };
        responses: {
            /** @description Successful Response */
            204: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    list_institution_groups_api_v1_admin_institution_groups_get: {
        parameters: {
            query?: {
                suggested?: components["schemas"]["InstitutionGroupKind"] | null;
                kind?: components["schemas"]["InstitutionGroupKind"] | null;
                q?: string | null;
                /** @description Page size */
                limit?: number;
                /** @description Items to skip */
                offset?: number;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Page_InstitutionGroupOut_"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    classify_institution_group_api_v1_admin_institution_groups__group_id__patch: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                group_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["GroupKindUpdate"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["InstitutionGroupOut"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    get_verification_switch_api_v1_admin_verification_switch_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["VerificationSwitchOut"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    set_verification_switch_api_v1_admin_verification_switch_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["VerificationSwitchUpdate"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["VerificationSwitchOut"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    list_imports_api_v1_admin_directory_imports_get: {
        parameters: {
            query?: {
                /** @description Page size */
                limit?: number;
                /** @description Items to skip */
                offset?: number;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Page_ImportRunOut_"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    get_import_api_v1_admin_directory_imports__run_id__get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                run_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ImportRunDetail"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    dry_run_import_api_v1_admin_directory_imports_dry_run_post: {
        parameters: {
            query: {
                /** @description e.g. "HD2024 (final)" */
                release: string;
                /** @description e.g. "HD2024.zip" */
                file_name: string;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/octet-stream": string;
            };
        };
        responses: {
            /** @description Successful Response */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ImportRunDetail"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    apply_import_api_v1_admin_directory_imports__run_id__apply_post: {
        parameters: {
            query: {
                confirm: string;
                /** @description e.g. "HD2024.zip" */
                file_name: string;
            };
            header?: never;
            path: {
                run_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/octet-stream": string;
            };
        };
        responses: {
            /** @description Successful Response */
            202: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ImportJobOut"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    rollback_import_api_v1_admin_directory_imports__run_id__rollback_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                run_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ConfirmBody"];
            };
        };
        responses: {
            /** @description Successful Response */
            202: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ImportJobOut"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    get_job_api_v1_admin_directory_jobs__job_id__get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                job_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ImportJobOut"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    get_review_api_v1_admin_directory_imports__run_id__review_get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                run_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ReviewOut"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    decide_sample_api_v1_admin_directory_imports__run_id__review__unitid__put: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                run_id: string;
                unitid: number;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["DecisionBody"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["SampleDecisionOut"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    validate_import_api_v1_admin_directory_imports__run_id__validate_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                run_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ConfirmBody"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ValidateOut"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    preview_publication_api_v1_admin_directory_imports__run_id__publication_preview_get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                run_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["PublicationPreview"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    publish_import_api_v1_admin_directory_imports__run_id__publish_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                run_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["PublishRunBody"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["PublishRunOut"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    list_directory_institutions_api_v1_admin_directory_institutions_get: {
        parameters: {
            query?: {
                run_id?: string | null;
                publication_status?: components["schemas"]["PublicationStatus"] | null;
                held?: boolean | null;
                operating_status?: components["schemas"]["OperatingStatus"] | null;
                q?: string | null;
                /** @description Page size */
                limit?: number;
                /** @description Items to skip */
                offset?: number;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Page_DirectoryInstitutionOut_"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    get_directory_institution_api_v1_admin_directory_institutions__university_id__get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                university_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["DirectoryInstitutionOut"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    publish_institution_api_v1_admin_directory_institutions__university_id__publish_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                university_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["DirectoryInstitutionOut"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    withdraw_institution_api_v1_admin_directory_institutions__university_id__withdraw_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                university_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ReasonBody"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["DirectoryInstitutionOut"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    hold_institution_api_v1_admin_directory_institutions__university_id__hold_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                university_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ReasonBody"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["DirectoryInstitutionOut"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    release_institution_hold_api_v1_admin_directory_institutions__university_id__release_hold_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                university_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ReasonBody"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["DirectoryInstitutionOut"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    list_program_imports_api_v1_admin_directory_program_imports_get: {
        parameters: {
            query?: {
                /** @description Page size */
                limit?: number;
                /** @description Items to skip */
                offset?: number;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Page_ImportRunOut_"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    get_program_import_api_v1_admin_directory_program_imports__run_id__get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                run_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProgramRunDetail"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    program_dry_run_api_v1_admin_directory_program_imports_dry_run_post: {
        parameters: {
            query: {
                /** @description e.g. "HD2024 (final)" */
                release: string;
                /** @description e.g. "HD2024.zip" */
                file_name: string;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/octet-stream": string;
            };
        };
        responses: {
            /** @description Successful Response */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProgramRunDetail"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    apply_program_import_api_v1_admin_directory_program_imports__run_id__apply_post: {
        parameters: {
            query: {
                confirm: string;
                /** @description e.g. "HD2024.zip" */
                file_name: string;
            };
            header?: never;
            path: {
                run_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/octet-stream": string;
            };
        };
        responses: {
            /** @description Successful Response */
            202: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ImportJobOut"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    rollback_program_import_api_v1_admin_directory_program_imports__run_id__rollback_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                run_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ConfirmBody"];
            };
        };
        responses: {
            /** @description Successful Response */
            202: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ImportJobOut"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    get_program_review_api_v1_admin_directory_program_imports__run_id__review_get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                run_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProgramReviewOut"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    decide_program_sample_api_v1_admin_directory_program_imports__run_id__review__unitid__put: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                run_id: string;
                unitid: number;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["DecisionBody"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProgramSampleOut"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    preview_program_publication_api_v1_admin_directory_program_imports__run_id__publication_preview_get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                run_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProgramPreviewOut"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    publish_program_import_api_v1_admin_directory_program_imports__run_id__publish_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                run_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["PublishRunBody"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProgramCountsOut"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    withdraw_program_import_api_v1_admin_directory_program_imports__run_id__withdraw_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                run_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ConfirmBody"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProgramCountsOut"];
                };
            };
            /** @description Validation error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
}
