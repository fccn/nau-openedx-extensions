"""
Tests of the student progress extraction of the partner integration API.

The tests of `test_api.py` and `test_facade.py` replace the grades, the completion and the
modulestore by mocks. The ones of this module complement them using a real course, with graded
problems, so the progress returned to the partners is the one really calculated by the platform.
"""
from common.djangoapps.student.models import CourseEnrollment
from common.djangoapps.student.tests.factories import UserFactory
from completion.models import BlockCompletion
from completion.test_utils import CompletionWaffleTestMixin
from crum import set_current_request
from lms.djangoapps.grades.tests.utils import answer_problem
from openedx.core.djangolib.testing.utils import get_mock_request
from rest_framework import status
from rest_framework.test import APIClient
from xmodule.capa.tests.response_xml_factory import MultipleChoiceResponseXMLFactory
from xmodule.modulestore.tests.django_utils import SharedModuleStoreTestCase
from xmodule.modulestore.tests.factories import BlockFactory, CourseFactory

from nau_openedx_extensions.custom_registration_form.factories import NauUserExtendedModelFactory
from nau_openedx_extensions.edxapp_wrapper.content import CourseOverview
from nau_openedx_extensions.partner_integration.exception import (
    PartnerIntegrationCourseOwnerException,
    PartnerIntegrationInternalErrorException,
)
from nau_openedx_extensions.partner_integration.facade import StudentProgressExportFacade
from nau_openedx_extensions.partner_integration.factories import PartnerAPIClientFactory

AUTH_TOKEN_ENDPOINT = "/nau-openedx-extensions/partner-integration/auth-token/"
STUDENT_PROGRESS_ENDPOINT = "/nau-openedx-extensions/partner-integration/data-extractor/student-progress/"
PARTNER_SECRET = "correct_password"
PARTNER_ORG = "PROGRESS_ORG"
OTHER_ORG = "OTHER_PROGRESS_ORG"
GRADING_POLICY = {
    "GRADER": [
        {
            "type": "Homework",
            "min_count": 2,
            "drop_count": 0,
            "short_label": "HW",
            "weight": 1.0,
        },
    ],
    "GRADE_CUTOFFS": {
        "Pass": 0.5,
    },
}


def create_partner_client(org):
    """Creates an active partner client, restricted to the courses of the given organization."""
    partner_client = PartnerAPIClientFactory.create(
        is_active=True,
        query_security_scope={"base_security_scope": {"org": org}},
    )
    partner_client.password = PARTNER_SECRET
    partner_client.save()

    return partner_client


def issue_token(partner_client):
    """Issues a real access token through the partner client authentication endpoint."""
    http_client = APIClient()
    http_client.credentials(
        HTTP_AUTHORIZATION=f"Token {PARTNER_SECRET}",
        HTTP_X_CLIENT_ID=partner_client.client_id,
    )
    response = http_client.post(AUTH_TOKEN_ENDPOINT, format="json")
    assert response.status_code == 200, f"Auth failed: {response.data}"

    return response.data["access_token"]


class StudentProgressTestCase(CompletionWaffleTestMixin, SharedModuleStoreTestCase):
    """
    Base of the student progress tests.

    The course has one section with two graded subsections, each one with a single unit that
    holds a single problem. The two subsections have the same weight, so each problem answered
    is worth half of the grade, and the grade to pass is exactly one half.
    """

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.course = CourseFactory.create(org=PARTNER_ORG, grading_policy=GRADING_POLICY)
        problem_xml = MultipleChoiceResponseXMLFactory().build_xml(
            question_text="The correct answer is Choice 3",
            choices=[False, False, True, False],
            choice_names=["choice_0", "choice_1", "choice_2", "choice_3"],
        )
        with cls.store.bulk_operations(cls.course.id):
            chapter = BlockFactory.create(parent=cls.course, category="chapter", display_name="Section")
            cls.units = []
            cls.problems = []
            for index in range(2):
                sequential = BlockFactory.create(
                    parent=chapter,
                    category="sequential",
                    display_name=f"Subsection {index}",
                    graded=True,
                    format="Homework",
                )
                unit = BlockFactory.create(parent=sequential, category="vertical", display_name=f"Unit {index}")
                cls.units.append(unit)
                cls.problems.append(BlockFactory.create(
                    parent=unit,
                    category="problem",
                    display_name=f"Problem {index}",
                    data=problem_xml,
                ))

    def setUp(self):
        super().setUp()
        self.override_waffle_switch(True)
        self.addCleanup(set_current_request, None)
        self.course_overview = CourseOverview.get_from_id(self.course.id)
        self.student = NauUserExtendedModelFactory.create().user
        CourseEnrollment.enroll(self.student, self.course.id)

    def answer(self, problem, student=None, score=1):
        """Registers the score of a student on a problem, as the LMS does when it is submitted."""
        request = get_mock_request(student or self.student)
        answer_problem(self.course, request, problem, score=score, max_value=1)

    def complete(self, block, student=None):
        """Marks a block as completed by a student."""
        BlockCompletion.objects.submit_completion(
            user=student or self.student,
            block_key=block.location,
            completion=1.0,
        )


class TestStudentProgressFacadeWithRealCourse(StudentProgressTestCase):
    """Tests of `StudentProgressExportFacade.get_student_progress` without mocks."""

    def setUp(self):
        super().setUp()
        self.facade = StudentProgressExportFacade()
        self.scope = {"base_security_scope": {"org": PARTNER_ORG}}

    def get_progress(self, course=None, student_id=None, nif=None, email=None, username=None, scope=None):
        """Executes the extraction, identifying the student by email when no identifier is given."""
        if not any([student_id, nif, email, username]):
            email = self.student.email

        return self.facade.get_student_progress(
            course or str(self.course.id), student_id, nif, email, username, scope or self.scope)

    def test_student_without_answers_has_no_grade(self):
        """A student that answered nothing has a grade of zero and does not pass."""
        progress = self.get_progress()

        self.assertEqual(progress["username"], self.student.username)
        self.assertEqual(progress["course_grade"].percent, 0)
        self.assertFalse(progress["course_grade"].passed)
        self.assertFalse(progress["user_has_passing_grade"])

    def test_grade_equal_to_the_cutoff_passes(self):
        """One of the two problems answered gives exactly the grade to pass, that is included."""
        self.answer(self.problems[0])

        progress = self.get_progress()

        self.assertEqual(progress["course_grade"].percent, 0.5)
        self.assertTrue(progress["course_grade"].passed)
        self.assertEqual(progress["course_grade"].letter_grade, "Pass")
        self.assertTrue(progress["user_has_passing_grade"])

    def test_every_problem_answered_gives_the_full_grade(self):
        """The grade is the sum of the weights of the answered subsections."""
        for problem in self.problems:
            self.answer(problem)

        progress = self.get_progress()

        self.assertEqual(progress["course_grade"].percent, 1)
        self.assertTrue(progress["user_has_passing_grade"])

    def test_wrong_answer_does_not_count(self):
        """A problem answered with a score of zero does not change the grade."""
        self.answer(self.problems[0], score=0)

        progress = self.get_progress()

        self.assertEqual(progress["course_grade"].percent, 0)
        self.assertFalse(progress["user_has_passing_grade"])

    def test_progress_is_of_the_requested_student_only(self):
        """The answers and the completion of a student are not reported on another one."""
        other_student = UserFactory.create()
        CourseEnrollment.enroll(other_student, self.course.id)
        for problem in self.problems:
            self.answer(problem, student=other_student)
            self.complete(problem, student=other_student)

        progress = self.get_progress()
        other_progress = self.get_progress(email=other_student.email)

        self.assertEqual(progress["course_grade"].percent, 0)
        self.assertEqual(progress["completion_summary"]["complete_count"], 0)
        self.assertEqual(other_progress["username"], other_student.username)
        self.assertEqual(other_progress["course_grade"].percent, 1)
        self.assertEqual(other_progress["completion_summary"]["complete_count"], 2)

    def test_completion_summary_counts_the_units(self):
        """A unit is counted as complete when its content is completed, the others stay incomplete."""
        self.complete(self.problems[0])

        self.assertEqual(
            self.get_progress()["completion_summary"],
            {"complete_count": 1, "incomplete_count": 1, "locked_count": 0},
        )

    def test_grading_policy_is_the_one_of_the_course(self):
        """The grading policy configured on the course is returned as it is."""
        progress = self.get_progress()

        self.assertEqual(progress["grading_policy"]["GRADE_CUTOFFS"], GRADING_POLICY["GRADE_CUTOFFS"])
        self.assertEqual(len(progress["grading_policy"]["GRADER"]), 1)
        self.assertEqual(progress["grading_policy"]["GRADER"][0]["type"], "Homework")
        self.assertEqual(progress["grading_policy"]["GRADER"][0]["weight"], 1.0)

    def test_student_is_found_by_each_identifier(self):
        """The id, the NIF, the username and the email identify the same student."""
        self.answer(self.problems[0])
        identifiers = {
            "student_id": self.student.id,
            "nif": self.student.nauuserextendedmodel.nif,
            "username": self.student.username,
            "email": self.student.email,
        }

        for name, value in identifiers.items():
            with self.subTest(identifier=name):
                progress = self.get_progress(**{name: value})

                self.assertEqual(progress["username"], self.student.username)
                self.assertEqual(progress["course_grade"].percent, 0.5)

    def test_student_not_enrolled_has_an_empty_progress(self):
        """The enrollment is not required: a student that never enrolled has a grade of zero."""
        not_enrolled = UserFactory.create()

        progress = self.get_progress(email=not_enrolled.email)

        self.assertEqual(progress["username"], not_enrolled.username)
        self.assertEqual(progress["course_grade"].percent, 0)
        self.assertFalse(progress["user_has_passing_grade"])

    def test_course_of_another_organization_is_refused(self):
        """An existing course is not extracted when it is out of the security scope of the client."""
        with self.assertRaises(PartnerIntegrationCourseOwnerException):
            self.get_progress(scope={"base_security_scope": {"org": OTHER_ORG}})

    def test_unknown_course_is_refused(self):
        """A course that does not exist is refused the same way as a course of another organization."""
        with self.assertRaises(PartnerIntegrationCourseOwnerException):
            self.get_progress(course=f"course-v1:{PARTNER_ORG}+UNKNOWN+2099")

    def test_unknown_student_is_an_internal_error(self):
        """Each identifier that matches no user ends on the internal error of the integration."""
        identifiers = {
            "student_id": 999999,
            "nif": "000000000",
            "username": "nobody",
            "email": "nobody@example.com",
        }

        for name, value in identifiers.items():
            with self.subTest(identifier=name):
                with self.assertRaises(PartnerIntegrationInternalErrorException):
                    self.get_progress(**{name: value})


class TestStudentIdentification(StudentProgressTestCase):
    """Tests of the student lookup, `StudentProgressExportFacade._get_student_user`."""

    def setUp(self):
        super().setUp()
        self.facade = StudentProgressExportFacade()
        self.other_student = NauUserExtendedModelFactory.create().user

    def find(self, student_id=None, nif=None, email=None, username=None):
        """Executes the lookup."""
        return self.facade._get_student_user(student_id, nif, email, username)  # pylint: disable=protected-access

    def test_student_is_found_by_nif(self):
        """Regression of fccn/nau-technical#902: the NIF lookup used the student id."""
        self.assertEqual(self.find(nif=self.student.nauuserextendedmodel.nif), self.student)

    def test_student_is_found_by_username(self):
        """Regression of fccn/nau-technical#903: the username was searched on the extended model."""
        self.assertEqual(self.find(username=self.student.username), self.student)

    def test_user_without_extended_model_is_found_by_username(self):
        """The username lookup does not depend on the NAU extended model."""
        plain_user = UserFactory.create()

        self.assertEqual(self.find(username=plain_user.username), plain_user)

    def test_identifiers_precedence(self):
        """When several identifiers are sent, the order is: id, NIF, username and then email."""
        other = self.other_student

        self.assertEqual(
            self.find(
                student_id=self.student.id,
                nif=other.nauuserextendedmodel.nif,
                username=other.username,
                email=other.email,
            ),
            self.student,
        )
        self.assertEqual(
            self.find(nif=self.student.nauuserextendedmodel.nif, username=other.username, email=other.email),
            self.student,
        )
        self.assertEqual(self.find(username=self.student.username, email=other.email), self.student)

    def test_identifier_of_higher_precedence_is_not_replaced_when_unknown(self):
        """An unknown identifier fails, the lookup does not fall back to the next one."""
        with self.assertRaises(PartnerIntegrationInternalErrorException):
            self.find(nif="000000000", email=self.student.email)


class TestStudentProgressEndpointWithRealCourse(StudentProgressTestCase):
    """Tests of `StudentProgressRestExportView`, from the request of the partner to the response."""

    def setUp(self):
        super().setUp()
        self.partner_client = create_partner_client(PARTNER_ORG)
        self.http_client = self.api(self.partner_client)

    def api(self, partner_client):
        """Returns an API client authenticated as the given partner client."""
        http_client = APIClient()
        http_client.credentials(HTTP_AUTHORIZATION=f"Bearer {issue_token(partner_client)}")

        return http_client

    def request_progress(self, http_client=None, **data):
        """Requests the progress of the student on the course, by email when no identifier is given."""
        data.setdefault("course", str(self.course.id))
        if not {"student_id", "nif", "email", "username"} & set(data):
            data["email"] = self.student.email

        return (http_client or self.http_client).post(STUDENT_PROGRESS_ENDPOINT, data=data, format="json")

    def test_response_of_a_student_without_answers(self):
        """The whole response of a student that did nothing on the course."""
        response = self.request_progress()

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        data = response.json()
        self.assertEqual(
            set(data),
            {"username", "user_has_passing_grade", "completion_summary", "course_grade", "grading_policy"},
        )
        self.assertEqual(data["username"], self.student.username)
        self.assertFalse(data["user_has_passing_grade"])
        self.assertEqual(data["completion_summary"], {"complete_count": 0, "incomplete_count": 2, "locked_count": 0})
        self.assertEqual(data["course_grade"], {"percent": 0.0, "letter_grade": None, "passed": False})
        self.assertEqual(set(data["grading_policy"]), {"grader", "grade_cutoffs"})
        self.assertEqual(data["grading_policy"]["grade_cutoffs"], {"Pass": 0.5})
        self.assertEqual(data["grading_policy"]["grader"][0]["type"], "Homework")

    def test_response_of_a_student_that_passed(self):
        """The grade and the completion are the ones registered for the student."""
        for problem in self.problems:
            self.answer(problem)
            self.complete(problem)

        response = self.request_progress()

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        data = response.json()
        self.assertTrue(data["user_has_passing_grade"])
        self.assertEqual(data["completion_summary"], {"complete_count": 2, "incomplete_count": 0, "locked_count": 0})
        self.assertEqual(data["course_grade"], {"percent": 1.0, "letter_grade": "Pass", "passed": True})

    def test_progress_follows_the_student_between_requests(self):
        """Each request reflects the current state, the previous response is not reused."""
        self.assertEqual(self.request_progress().json()["course_grade"]["percent"], 0.0)

        self.answer(self.problems[0])
        self.assertEqual(self.request_progress().json()["course_grade"]["percent"], 0.5)

        self.answer(self.problems[1])
        self.assertEqual(self.request_progress().json()["course_grade"]["percent"], 1.0)

    def test_completion_follows_the_student_between_requests(self):
        """The completion registered after a request is reported on the next one."""
        self.assertEqual(self.request_progress().json()["completion_summary"]["complete_count"], 0)

        self.complete(self.problems[0])
        self.assertEqual(
            self.request_progress().json()["completion_summary"],
            {"complete_count": 1, "incomplete_count": 1, "locked_count": 0},
        )

    def test_student_is_found_by_each_identifier(self):
        """The four identifiers accepted by the endpoint return the same student."""
        identifiers = {
            "student_id": self.student.id,
            "nif": self.student.nauuserextendedmodel.nif,
            "username": self.student.username,
            "email": self.student.email,
        }

        for name, value in identifiers.items():
            with self.subTest(identifier=name):
                response = self.request_progress(**{name: value})

                self.assertEqual(response.status_code, status.HTTP_200_OK)
                self.assertEqual(response.json()["username"], self.student.username)

    def test_partner_of_another_organization_is_forbidden(self):
        """A partner client only extracts the progress on the courses of its own organization."""
        for problem in self.problems:
            self.answer(problem)
        other_http_client = self.api(create_partner_client(OTHER_ORG))

        response = self.request_progress(other_http_client)

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(set(response.json()), {"error"})

    def test_unknown_course_is_forbidden(self):
        """An unknown course has the same response as a course of another organization."""
        other_http_client = self.api(create_partner_client(OTHER_ORG))

        unknown = self.request_progress(course=f"course-v1:{PARTNER_ORG}+UNKNOWN+2099")
        not_owned = self.request_progress(other_http_client)

        self.assertEqual(unknown.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(unknown.json(), not_owned.json())

    def test_unknown_student_does_not_expose_data(self):
        """An unknown student is answered with an error, without progress data."""
        response = self.request_progress(email="nobody@example.com")

        self.assertEqual(response.status_code, status.HTTP_500_INTERNAL_SERVER_ERROR)
        self.assertEqual(set(response.json()), {"error"})

    def test_deactivated_client_is_refused(self):
        """A partner client deactivated after its token was issued no longer extracts progress."""
        self.partner_client.is_active = False
        self.partner_client.save()

        response = self.request_progress()

        self.assertIn(response.status_code, (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN))
        self.assertNotIn("course_grade", response.json())

    def test_request_without_token_is_refused(self):
        """The endpoint is not available without the token of a partner client."""
        response = self.request_progress(APIClient())

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_only_post_is_allowed(self):
        """The progress is only extracted through POST."""
        for method in ("get", "put", "patch", "delete"):
            with self.subTest(method=method):
                response = getattr(self.http_client, method)(STUDENT_PROGRESS_ENDPOINT)

                self.assertEqual(response.status_code, status.HTTP_405_METHOD_NOT_ALLOWED)
