"""项目和默认四格一次提交，全部读取与修改先经过所有者依赖。"""

from fastapi import APIRouter, Response
from sqlalchemy import delete, select

from app.api.dependencies import CurrentUser, Database, OwnedProject
from app.api.schemas import ProjectPatch, ProjectRead, StartProject
from app.core.project_formats import PROJECT_FORMATS
from app.models import Character, Page, Panel, Project

router = APIRouter(prefix="/api/projects")


@router.post("", response_model=ProjectRead, status_code=201)
async def create_project(body: StartProject, db: Database, user: CurrentUser):
    project = Project(owner_id=user.id, **body.model_dump(exclude={"pitch"}))
    db.add(project)
    await db.flush()
    spec = PROJECT_FORMATS[body.format]
    page = Page(project_id=project.id, index=0, layout=spec.layout)
    db.add(page)
    await db.flush()
    if body.pitch:
        db.add(Character(project_id=project.id, **body.pitch.character.model_dump()))
    db.add_all(
        Panel(
            project_id=project.id,
            page_id=page.id,
            index=index,
            **(
                body.pitch.panels[index].model_dump()
                if body.pitch
                else dict(scene="", action="", expression="", shot="", dialogue="")
            ),
        )
        for index in range(spec.panel_count)
    )
    await db.commit()
    return project


@router.get("", response_model=list[ProjectRead])
async def list_projects(db: Database, user: CurrentUser):
    return (
        await db.scalars(select(Project).where(Project.owner_id == user.id).order_by(Project.id))
    ).all()


@router.get("/{project_id}", response_model=ProjectRead)
async def get_project(project: OwnedProject):
    return project


@router.patch("/{project_id}", response_model=ProjectRead)
async def update_project(body: ProjectPatch, project: OwnedProject, db: Database):
    for field, value in body.model_dump(exclude_unset=True).items():
        setattr(project, field, value)
    await db.commit()
    return project


@router.delete("/{project_id}", status_code=204)
async def delete_project(project: OwnedProject, db: Database):
    """按外键顺序删除本阶段子资源，保留独立的资产记录。"""
    for model in (Character, Panel, Page):
        await db.execute(delete(model).where(model.project_id == project.id))
    await db.delete(project)
    await db.commit()
    return Response(status_code=204)
