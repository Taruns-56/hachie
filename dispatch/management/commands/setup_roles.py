import os

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.contrib.contenttypes.models import ContentType
from django.core.management.base import BaseCommand

from dispatch.models import (
    Assignment,
    AuditLog,
    FieldReport,
    Hazard,
    RescueUnit,
    RoadEdge,
    RoadNode,
    SOSRequest,
)
from dispatch.services.authz import (
    ALL_ROLES,
    ROLE_ADMIN,
    ROLE_CITIZEN,
    ROLE_COORDINATOR,
    ROLE_DISPATCHER,
    ROLE_VOLUNTEER,
)


def _perms(model, actions):
    ct = ContentType.objects.get_for_model(model)
    codenames = [f"{action}_{model._meta.model_name}" for action in actions]
    return Permission.objects.filter(content_type=ct, codename__in=codenames)


class Command(BaseCommand):
    help = "Idempotently create Django groups and permissions for Hachie RBAC roles."

    def add_arguments(self, parser):
        parser.add_argument(
            "--create-demo-users",
            action="store_true",
            help=(
                "Create demo users for each role using passwords from environment variables "
                "(DEMO_CITIZEN_PASSWORD, DEMO_VOLUNTEER_PASSWORD, DEMO_COORDINATOR_PASSWORD, "
                "DEMO_DISPATCHER_PASSWORD). No hardcoded passwords are used."
            ),
        )

    def handle(self, *args, **options):
        role_permissions = {
            ROLE_CITIZEN: [
                _perms(SOSRequest, ["add", "view"]),
            ],
            ROLE_VOLUNTEER: [
                _perms(SOSRequest, ["view"]),
                _perms(FieldReport, ["add", "view"]),
                _perms(RescueUnit, ["view"]),
                _perms(RoadNode, ["view"]),
                _perms(RoadEdge, ["view"]),
                _perms(Hazard, ["view"]),
            ],
            ROLE_COORDINATOR: [
                _perms(SOSRequest, ["add", "view", "change"]),
                _perms(FieldReport, ["add", "view"]),
                _perms(RescueUnit, ["view"]),
                _perms(RoadNode, ["view"]),
                _perms(RoadEdge, ["view"]),
                _perms(Hazard, ["view"]),
                _perms(Assignment, ["add", "view"]),
            ],
            ROLE_DISPATCHER: [
                _perms(SOSRequest, ["add", "view", "change"]),
                _perms(FieldReport, ["add", "view"]),
                _perms(RescueUnit, ["view", "change"]),
                _perms(RoadNode, ["view"]),
                _perms(RoadEdge, ["view", "change"]),
                _perms(Hazard, ["view", "add", "change"]),
                _perms(Assignment, ["add", "view", "change"]),
                _perms(AuditLog, ["view"]),
            ],
            ROLE_ADMIN: [
                _perms(SOSRequest, ["add", "view", "change", "delete"]),
                _perms(FieldReport, ["add", "view", "change", "delete"]),
                _perms(RescueUnit, ["add", "view", "change", "delete"]),
                _perms(RoadNode, ["add", "view", "change", "delete"]),
                _perms(RoadEdge, ["add", "view", "change", "delete"]),
                _perms(Hazard, ["add", "view", "change", "delete"]),
                _perms(Assignment, ["add", "view", "change"]),
                _perms(AuditLog, ["view"]),
            ],
        }

        groups = {}
        for role_name in ALL_ROLES:
            group, created = Group.objects.get_or_create(name=role_name)
            combined_perms = []
            for queryset in role_permissions.get(role_name, []):
                combined_perms.extend(queryset)
            group.permissions.set(combined_perms)
            groups[role_name] = group
            status = "Created" if created else "Updated"
            self.stdout.write(f"{status} role group: {role_name} ({len(combined_perms)} perms)")

        User = get_user_model()
        admin_group = groups[ROLE_ADMIN]
        for superuser in User.objects.filter(is_superuser=True):
            if not superuser.groups.filter(name=ROLE_ADMIN).exists():
                superuser.groups.add(admin_group)
                self.stdout.write(f"Added superuser '{superuser.username}' to {ROLE_ADMIN} group.")

        if options["create_demo_users"]:
            specs = [
                ("demo_citizen", ROLE_CITIZEN, "DEMO_CITIZEN_PASSWORD", False),
                ("demo_volunteer", ROLE_VOLUNTEER, "DEMO_VOLUNTEER_PASSWORD", False),
                ("demo_coordinator", ROLE_COORDINATOR, "DEMO_COORDINATOR_PASSWORD", False),
                ("demo_dispatcher", ROLE_DISPATCHER, "DEMO_DISPATCHER_PASSWORD", True),
            ]
            for username, role_name, env_var, is_staff in specs:
                password = os.environ.get(env_var)
                if not password:
                    self.stdout.write(
                        self.style.WARNING(
                            f"Skipped '{username}': set {env_var} environment variable to create."
                        )
                    )
                    continue
                user, created = User.objects.get_or_create(
                    username=username,
                    defaults={
                        "email": f"{username}@example.local",
                        "is_staff": is_staff,
                        "is_active": True,
                    },
                )
                if created:
                    user.set_password(password)
                    user.save()
                    self.stdout.write(self.style.SUCCESS(f"Created demo user '{username}' ({role_name})."))
                else:
                    self.stdout.write(f"Demo user '{username}' already exists; ensuring role '{role_name}'.")
                user.groups.set([groups[role_name]])

        self.stdout.write(self.style.SUCCESS("RBAC role setup complete."))
